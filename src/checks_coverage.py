"""Why does the safe time of the baseline cover only about 82% of later trips? (stage 5)
Run from the repo root: python src/checks_coverage.py

Layout A (pickup zone x day type x draft time block, then borough, then whole city), group size 30.
Coverage = the share of trips that took no longer than the safe time (the target is 90%).
Holiday trips are left out. Reads data/processed/; changes nothing.
"""

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

MIN_TRIPS = 30
QUANTILE = 0.9

blocks = {
    "weekday": [(0, 4), (5, 6), (7, 11), (12, 13), (14, 17), (18, 19), (20, 23)],
    "weekend": [(0, 9), (10, 11), (12, 17), (18, 20), (21, 23)],
}


def block_label(day_type, hour):
    for start, end in blocks[day_type]:
        if start <= hour <= end:
            return f"{start:02d}-{end:02d}"


con = duckdb.connect()
trips = con.sql("""
  SELECT month(t.tpep_pickup_datetime) AS month,
    CAST(t.tpep_pickup_datetime AS DATE) AS day,
    hour(t.tpep_pickup_datetime) AS hour,
    t.PULocationID AS zone,
    z.Borough AS borough,
    t.day_type,
    t.high_fare,
    t.duration_minutes
  FROM read_parquet('data/processed/trips_2025.parquet') AS t
  JOIN read_parquet('data/processed/zones.parquet') AS z
    ON z.LocationID = t.PULocationID
  WHERE t.day_type IN ('weekday', 'weekend')
""").df()
trips["block"] = [block_label(d, h) for d, h in zip(trips["day_type"], trips["hour"])]
print("trips used:", len(trips))

levels = [
    ("zone x day type x block", ["zone", "day_type", "block"]),
    ("borough x day type x block", ["borough", "day_type", "block"]),
    ("whole city x day type x block", ["day_type", "block"]),
]


def make_table(train, keys, cautious):
    grouped = train.groupby(keys)["duration_minutes"]
    table = pd.DataFrame({"n": grouped.size(), "p90": grouped.quantile(QUANTILE)})
    if cautious:
        ordinary = train[~train["high_fare"]].groupby(keys)["duration_minutes"]
        second = pd.DataFrame({"n_ordinary": ordinary.size(), "p90_ordinary": ordinary.quantile(QUANTILE)})
        table = table.join(second)
        use_second = (table["n_ordinary"] >= MIN_TRIPS) & (table["p90_ordinary"] > table["p90"])
        table["p90"] = np.where(use_second, table["p90_ordinary"], table["p90"])
    return table.reset_index()


def predict_safe_time(train, test, cautious):
    safe = pd.Series(np.nan, index=test.index)
    level_used = pd.Series(-1, index=test.index)
    for number, (name, keys) in enumerate(levels):
        table = make_table(train, keys, cautious)
        merged = test[keys].merge(table, on=keys, how="left")
        merged.index = test.index
        usable = safe.isna() & (merged["n"] >= MIN_TRIPS)
        safe[usable] = merged.loc[usable, "p90"]
        level_used[usable] = number
    return safe, level_used


def coverage(test, safe, label, bootstrap=True):
    covered = (test["duration_minutes"] <= safe).astype(float)
    percent = 100 * covered.mean()
    text = f"{label:<58} {percent:6.1f}%   n={len(test):>6}"
    if bootstrap:
        per_day = pd.DataFrame({"covered": covered, "day": test["day"]}).groupby("day")["covered"].agg(["sum", "count"])
        sums, counts = per_day["sum"].to_numpy(), per_day["count"].to_numpy()
        rng = np.random.default_rng(5)
        draws = []
        for _ in range(1000):
            chosen = rng.integers(0, len(per_day), len(per_day))
            draws.append(100 * sums[chosen].sum() / counts[chosen].sum())
        low, high = np.percentile(draws, [2.5, 97.5])
        text += f"   95% range {low:.1f} to {high:.1f}   days={len(per_day)}"
    print(text)
    return covered


# ---------------------------------------------------------------- 1
print()
print("=" * 78)
print("1. COVERAGE ON THE TRIPS THE TABLE WAS BUILT FROM, AND ON LATER TRIPS")
print("=" * 78)

train = trips[trips["month"] <= 9]
test = trips[trips["month"] >= 10].copy()

safe_in_sample, _ = predict_safe_time(train, train, cautious=False)
coverage(train, safe_in_sample, "January-September, tested on the same trips")

safe_plain, level_plain = predict_safe_time(train, test, cautious=False)
covered_plain = coverage(test, safe_plain, "trained January-September, tested October-December")

safe_cautious, _ = predict_safe_time(train, test, cautious=True)
coverage(test, safe_cautious, "same, with the cautious safe time rule")

train_late = trips[(trips["month"] >= 3) & (trips["month"] <= 9)]
safe_late, _ = predict_safe_time(train_late, test, cautious=False)
coverage(test, safe_late, "trained March-September (without January and February)")

safe_late_cautious, _ = predict_safe_time(train_late, test, cautious=True)
coverage(test, safe_late_cautious, "trained March-September, with the cautious rule")

print()
print("average safe time given (minutes): plain %.1f | cautious %.1f | March-September %.1f"
      % (safe_plain.mean(), safe_cautious.mean(), safe_late.mean()))
print("average actual duration: January-September %.1f | October-December %.1f"
      % (train["duration_minutes"].mean(), test["duration_minutes"].mean()))
print("90th percentile of all trips: January-September %.1f | October-December %.1f"
      % (train["duration_minutes"].quantile(0.9), test["duration_minutes"].quantile(0.9)))

# ---------------------------------------------------------------- 2
print()
print("=" * 78)
print("2. MONTH BY MONTH: TRAIN ON ALL EARLIER MONTHS, TEST ON THE NEXT ONE")
print("=" * 78)

rows = []
for month in range(4, 13):
    train_month = trips[trips["month"] < month]
    test_month = trips[trips["month"] == month]
    plain, _ = predict_safe_time(train_month, test_month, cautious=False)
    cautious, _ = predict_safe_time(train_month, test_month, cautious=True)
    rows.append({
        "month": month,
        "training trips": len(train_month),
        "test trips": len(test_month),
        "coverage plain %": round(100 * (test_month["duration_minutes"] <= plain).mean(), 1),
        "coverage cautious %": round(100 * (test_month["duration_minutes"] <= cautious).mean(), 1),
        "month P90 of all trips": round(test_month["duration_minutes"].quantile(0.9), 1),
        "training P90 of all trips": round(train_month["duration_minutes"].quantile(0.9), 1),
    })
print(pd.DataFrame(rows).to_string(index=False))

# ---------------------------------------------------------------- 3
print()
print("=" * 78)
print("3. WHERE IS THE SHORTFALL? (trained January-September, tested October-December, plain safe time)")
print("=" * 78)

detail = test.copy()
detail["covered"] = covered_plain
detail["level"] = level_plain.map(lambda number: levels[number][0])

for column in ("day_type", "level", "borough", "month"):
    table = detail.groupby(column)["covered"].agg(["mean", "count"])
    table["mean"] = (100 * table["mean"]).round(1)
    print()
    print(f"by {column}:")
    print(table.rename(columns={"mean": "coverage %", "count": "trips"}).to_string())

by_block = detail.groupby(["day_type", "block"])["covered"].agg(["mean", "count"])
by_block["mean"] = (100 * by_block["mean"]).round(1)
print()
print("by day type and time block:")
print(by_block.rename(columns={"mean": "coverage %", "count": "trips"}).to_string())
