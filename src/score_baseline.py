"""Score the baseline table on later trips, with rolling monthly folds (stage 5).
Run from the repo root, after src/clean.py:  python src/score_baseline.py 2025

For each fold, the table is built from the earlier months of the same period (src/baseline.py), and the
trips of the test month are scored against it. Folds, as decided on 2026-12-02:
  March-December period: test April to December, each on a table of the months from March up to the month before
  January-February period: test February on a table built from January
The headline is September to December (the late folds, where most trips are answered from the zone level).
Holiday trips are left out of the tables and of the scores.

Metrics (decided on 2026-12-02), each with the number of trips and a 95% range from resampling whole days:
  typical time: average error per trip (minutes); difference between the table's median and the actual median
                of the same group (groups with 100 or more test trips; no range, few groups)
  safe time:    share of trips within it (target 90%); average safe time (minutes); pinball loss
Breakdowns of the headline: borough, day type, time block, level of the answer. A cell with fewer than 100 test
trips is not shown. With many cells, some will look poor by chance.

Writes data/processed/baseline_scores_<year>.parquet, so a model can be compared with it.
"""

import sys
import duckdb
import numpy as np
import pandas as pd

import baseline

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

data_year = sys.argv[1] if len(sys.argv) > 1 else "2025"
if not (data_year.isdigit() and len(data_year) == 4):
    raise SystemExit(f"the year must have four digits, for example 2025, not {data_year}")

QUANTILE = 0.9
MIN_CELL = 100
RESAMPLES = 1000
HEADLINE_MONTHS = [9, 10, 11, 12]

# ---------------------------------------------------------------- 1. read
con = duckdb.connect()
trips = con.sql(f"""
  SELECT month(t.tpep_pickup_datetime) AS month,
    CAST(t.tpep_pickup_datetime AS DATE) AS day,
    hour(t.tpep_pickup_datetime) AS hour,
    t.PULocationID AS zone,
    z.Borough AS borough,
    t.day_type,
    t.high_fare,
    t.duration_minutes
  FROM read_parquet('data/processed/trips_{data_year}.parquet') AS t
  JOIN read_parquet('data/processed/zones.parquet') AS z
    ON z.LocationID = t.PULocationID
  WHERE t.day_type IN ('weekday', 'weekend')
  ORDER BY t.tpep_pickup_datetime, t.PULocationID, t.duration_minutes
""").df()
trips["period"] = np.where(trips["month"] <= 2, "Jan-Feb", "Mar-Dec")
trips["block"] = [baseline.block_label(d, h) for d, h in zip(trips["day_type"], trips["hour"])]

zones = con.sql("""
  SELECT LocationID AS zone, Zone AS zone_name, Borough AS borough
  FROM read_parquet('data/processed/zones.parquet')
  WHERE LocationID NOT IN (264, 265)
""").df()
print("year", data_year, "| trips used (weekday and weekend):", len(trips))

# ---------------------------------------------------------------- 2. the folds
folds = [(month, "Mar-Dec", list(range(3, month))) for month in range(4, 13)] + [(2, "Jan-Feb", [1])]

scored_parts = []
fold_info = []
for test_month, period, train_months in folds:
    train = trips[(trips["period"] == period) & (trips["month"].isin(train_months))]
    test = trips[trips["month"] == test_month]
    table = baseline.build_table(train, zones, period, with_ranges=False)
    answers = table[["zone", "day_type", "hour", "typical_minutes", "typical_level", "safe_minutes", "safe_level"]]
    scored = test.merge(answers, on=["zone", "day_type", "hour"], how="left")
    if scored[["typical_minutes", "safe_minutes"]].isna().any().any():
        raise SystemExit(f"score, fold {test_month}: some test trips have no answer in the table")
    scored["fold"] = test_month
    scored_parts.append(scored)
    fold_info.append({"fold": test_month, "period": period, "training trips": len(train), "test trips": len(test)})
    print(f"  fold {test_month:>2} ({period}): training trips {len(train):>7}, test trips {len(test):>6}")

scored = pd.concat(scored_parts, ignore_index=True)
gap = scored["duration_minutes"] - scored["safe_minutes"]
scored["abs_error"] = (scored["duration_minutes"] - scored["typical_minutes"]).abs()
scored["covered"] = (scored["duration_minutes"] <= scored["safe_minutes"]).astype(float)
scored["pinball"] = np.where(gap >= 0, QUANTILE * gap, (1 - QUANTILE) * (-gap))


# ---------------------------------------------------------------- 3. metrics
def summarise(frame, seed=1):
    """The metrics of a set of scored trips, with 95% ranges from resampling whole days."""
    per_day = frame.groupby("day").agg(
        trips=("abs_error", "size"), error=("abs_error", "sum"), covered=("covered", "sum"),
        safe=("safe_minutes", "sum"), pinball=("pinball", "sum"))
    trips_per_day = per_day["trips"].to_numpy(dtype=float)
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(per_day), (RESAMPLES, len(per_day)))
    total = trips_per_day[picks].sum(axis=1)
    result = {"trips": len(frame), "days": len(per_day)}
    for name, column, scale in (("typical_error", "error", 1.0), ("within_safe_pct", "covered", 100.0),
                                ("average_safe", "safe", 1.0), ("pinball", "pinball", 1.0)):
        values = per_day[column].to_numpy(dtype=float)
        result[name] = scale * values.sum() / trips_per_day.sum()
        draws = scale * values[picks].sum(axis=1) / total
        result[name + "_low"], result[name + "_high"] = np.percentile(draws, [2.5, 97.5])
    return result


def group_median_difference(frame):
    """The table's median against the actual median of the same group (groups with 100+ test trips)."""
    groups = frame.groupby(["fold", "zone", "day_type", "hour"]).agg(
        n=("duration_minutes", "size"), actual=("duration_minutes", "median"), predicted=("typical_minutes", "first"))
    groups = groups[groups["n"] >= MIN_CELL]
    if groups.empty:
        return np.nan, 0
    difference = (groups["predicted"] - groups["actual"]).abs()
    return float((difference * groups["n"]).sum() / groups["n"].sum()), len(groups)


def line(label, result, median_difference):
    return (f"{label:<26} trips {result['trips']:>6} | days {result['days']:>3} | "
            f"typical error {result['typical_error']:5.2f} ({result['typical_error_low']:.2f} to {result['typical_error_high']:.2f}) | "
            f"within safe {result['within_safe_pct']:5.1f}% ({result['within_safe_pct_low']:.1f} to {result['within_safe_pct_high']:.1f}) | "
            f"average safe {result['average_safe']:5.1f} | pinball {result['pinball']:.3f} ({result['pinball_low']:.3f} to {result['pinball_high']:.3f}) | "
            f"group median gap {median_difference[0]:.2f} ({median_difference[1]} groups)")


saved_rows = []


def record(scope, by, value, result, median_difference):
    row = {"scope": scope, "by": by, "value": str(value), **result,
           "group_median_difference": median_difference[0], "groups_compared": median_difference[1]}
    saved_rows.append(row)


# ---------------------------------------------------------------- 4. every fold
print()
print("=" * 100)
print("EVERY FOLD (the early folds are thin: most answers come from the borough or the city)")
print("=" * 100)
for test_month, period, train_months in folds:
    part = scored[scored["fold"] == test_month]
    result = summarise(part)
    difference = group_median_difference(part)
    print(line(f"fold {test_month:>2} ({period})", result, difference))
    record("fold", "test month", test_month, result, difference)

# ---------------------------------------------------------------- 5. the headline
headline = scored[(scored["period"] == "Mar-Dec") & (scored["month"].isin(HEADLINE_MONTHS))]
print()
print("=" * 100)
print("HEADLINE: SEPTEMBER TO DECEMBER (tables built from March up to the month before)")
print("=" * 100)
result = summarise(headline)
difference = group_median_difference(headline)
print(line("September to December", result, difference))
record("headline", "months", "9-12", result, difference)

print()
print("spread across the four late folds (share within the safe time):",
      ", ".join(f"{m}: {100 * headline[headline['month'] == m]['covered'].mean():.1f}%" for m in HEADLINE_MONTHS))

# ---------------------------------------------------------------- 6. breakdowns of the headline
print()
print("=" * 100)
print(f"BREAKDOWNS OF THE HEADLINE (cells with fewer than {MIN_CELL} test trips are not shown)")
print("=" * 100)
headline = headline.copy()
headline["day_type and block"] = headline["day_type"] + " " + headline["block"]
for column in ("borough", "day_type", "day_type and block", "typical_level", "safe_level"):
    print()
    print("by", column)
    for value, part in headline.groupby(column):
        if len(part) < MIN_CELL:
            continue
        result = summarise(part)
        difference = group_median_difference(part)
        print(line(str(value), result, difference))
        record("breakdown", column, value, result, difference)

print()
print("the first folds and the period breakdown (all folds):")
for value, part in scored.groupby("period"):
    result = summarise(part)
    difference = group_median_difference(part)
    print(line(f"period {value}", result, difference))
    record("breakdown", "period (all folds)", value, result, difference)

# ---------------------------------------------------------------- 7. save
path = f"data/processed/baseline_scores_{data_year}.parquet"
scores = pd.DataFrame(saved_rows)
con.register("scores", scores)
con.sql(f"COPY scores TO '{path}' (FORMAT PARQUET)")
rows_in_file = con.sql(f"SELECT count(*) FROM read_parquet('{path}')").fetchone()[0]
if rows_in_file != len(scores):
    raise SystemExit("score, the file does not hold the rows of the table")
print()
print("saved:", path, "| rows", rows_in_file)
print("checks passed")
