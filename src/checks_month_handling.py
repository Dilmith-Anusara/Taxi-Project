"""How should the baseline table treat the month? (stage 5)
Run from the repo root: python src/checks_month_handling.py

Options: (1) the whole year pooled, (2) two periods (January-February and March-December),
(3) one table for each month. Layout A: pickup zone x day type x draft time block.
Holiday trips are left out. Reads data/processed/; changes nothing.
"""

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

QUANTILE = 0.9
MIN_TRIPS = 30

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
    t.duration_minutes
  FROM read_parquet('data/processed/trips_2025.parquet') AS t
  JOIN read_parquet('data/processed/zones.parquet') AS z
    ON z.LocationID = t.PULocationID
  WHERE t.day_type IN ('weekday', 'weekend')
""").df()
trips["block"] = [block_label(d, h) for d, h in zip(trips["day_type"], trips["hour"])]
trips["period"] = np.where(trips["month"] <= 2, "Jan-Feb", "Mar-Dec")
print("trips used:", len(trips))

# ---------------------------------------------------------------- 1
print()
print("=" * 78)
print("1. HOW BIG ARE THE GROUPS UNDER EACH OPTION? (group = zone x day type x block x month handling)")
print("=" * 78)

options = {
    "1. whole year pooled": ["zone", "day_type", "block"],
    "2. two periods": ["zone", "day_type", "block", "period"],
    "3. each month": ["zone", "day_type", "block", "month"],
}
rows = []
for name, keys in options.items():
    sizes = trips.groupby(keys).size().rename("n").reset_index()
    merged = trips.merge(sizes, on=keys)
    rows.append({
        "option": name,
        "groups": len(sizes),
        "groups with 30+": int((sizes["n"] >= 30).sum()),
        "trips in groups of 30+ %": round(100 * (merged["n"] >= 30).mean(), 1),
        "trips in groups of 50+ %": round(100 * (merged["n"] >= 50).mean(), 1),
        "trips in groups of 100+ %": round(100 * (merged["n"] >= 100).mean(), 1),
        "middle group size": int(sizes["n"].median()),
    })
print(pd.DataFrame(rows).to_string(index=False))

# ---------------------------------------------------------------- 2
print()
print("=" * 78)
print("2. HOW DIFFERENT ARE JANUARY-FEBRUARY AND MARCH-DECEMBER? (whole days resampled)")
print("=" * 78)


def stats(values):
    return np.median(values), np.percentile(values, 90)


def period_difference(data, label):
    january = data[data["period"] == "Jan-Feb"]
    rest = data[data["period"] == "Mar-Dec"]
    days_jan = [group["duration_minutes"].to_numpy() for _, group in january.groupby("day")]
    days_rest = [group["duration_minutes"].to_numpy() for _, group in rest.groupby("day")]
    observed = np.array(stats(np.concatenate(days_jan))) - np.array(stats(np.concatenate(days_rest)))
    rng = np.random.default_rng(3)
    draws = []
    for _ in range(1000):
        pick_jan = rng.integers(0, len(days_jan), len(days_jan))
        pick_rest = rng.integers(0, len(days_rest), len(days_rest))
        a = np.array(stats(np.concatenate([days_jan[i] for i in pick_jan])))
        b = np.array(stats(np.concatenate([days_rest[i] for i in pick_rest])))
        draws.append(a - b)
    draws = np.array(draws)
    print(f"{label:<9} Jan-Feb trips {len(january):>6} ({len(days_jan)} days), Mar-Dec trips {len(rest):>6} ({len(days_rest)} days)")
    for index, name in enumerate(("typical", "safe")):
        low, high = np.percentile(draws[:, index], [2.5, 97.5])
        a_value = stats(january["duration_minutes"])[index]
        b_value = stats(rest["duration_minutes"])[index]
        print(f"   {name:<8} Jan-Feb {a_value:6.1f} | Mar-Dec {b_value:6.1f} | difference {observed[index]:+6.1f} (95% range {low:+.1f} to {high:+.1f})")


period_difference(trips, "all")
for day_type in ("weekday", "weekend"):
    period_difference(trips[trips["day_type"] == day_type], day_type)

print()
print("same groups in both periods: zone x day type x block with 50+ trips in each period")
by_period = trips.groupby(["zone", "day_type", "block", "period"])["duration_minutes"].agg(
    n="size", median="median", p90=lambda s: s.quantile(QUANTILE)
).reset_index()
wide = by_period.pivot(index=["zone", "day_type", "block"], columns="period")
wide = wide.dropna()
wide = wide[(wide[("n", "Jan-Feb")] >= 50) & (wide[("n", "Mar-Dec")] >= 50)]
gap_median = wide[("median", "Jan-Feb")] - wide[("median", "Mar-Dec")]
gap_p90 = wide[("p90", "Jan-Feb")] - wide[("p90", "Mar-Dec")]
print(f"  groups compared: {len(wide)}")
print(f"  typical time: January-February quicker by over 10 minutes in {int((gap_median < -10).sum())}, "
      f"slower by over 10 in {int((gap_median > 10).sum())}; middle gap {gap_median.median():+.1f} minutes")
print(f"  safe time:    January-February quicker by over 10 minutes in {int((gap_p90 < -10).sum())}, "
      f"slower by over 10 in {int((gap_p90 > 10).sum())}; middle gap {gap_p90.median():+.1f} minutes")

# ---------------------------------------------------------------- 3
print()
print("=" * 78)
print("3. TIME-ORDERED TEST: POOLED YEAR AGAINST THE PERIOD OF THE TEST MONTHS")
print("=" * 78)
print("test: October-December 2025. Pooled = built from January-September. Two periods = built from March-September.")

levels = [
    ["zone", "day_type", "block"],
    ["borough", "day_type", "block"],
    ["day_type", "block"],
]


def make_table(train, keys):
    grouped = train.groupby(keys)["duration_minutes"]
    return pd.DataFrame({"n": grouped.size(), "median": grouped.median(), "p90": grouped.quantile(QUANTILE)}).reset_index()


def predict(train, test):
    predicted_median = pd.Series(np.nan, index=test.index)
    predicted_p90 = pd.Series(np.nan, index=test.index)
    for keys in levels:
        table = make_table(train, keys)
        merged = test[keys].merge(table, on=keys, how="left")
        merged.index = test.index
        usable = predicted_median.isna() & (merged["n"] >= MIN_TRIPS)
        predicted_median[usable] = merged.loc[usable, "median"]
        predicted_p90[usable] = merged.loc[usable, "p90"]
    return predicted_median, predicted_p90


test = trips[trips["month"] >= 10].copy()
train_pooled = trips[trips["month"] <= 9]
train_period = trips[(trips["month"] >= 3) & (trips["month"] <= 9)]


def per_day(predicted_median, predicted_p90):
    actual = test["duration_minutes"]
    gap = actual - predicted_p90
    table = pd.DataFrame({
        "abs_error": (actual - predicted_median).abs(),
        "pinball": np.where(gap >= 0, QUANTILE * gap, (1 - QUANTILE) * (-gap)),
        "covered": (actual <= predicted_p90).astype(float),
        "trips": 1,
        "day": test["day"],
    }, index=test.index)
    return table.groupby("day").sum()


pooled_days = per_day(*predict(train_pooled, test))
period_days = per_day(*predict(train_period, test))


def metrics(table, chosen):
    part = table.iloc[chosen]
    count = part["trips"].sum()
    return np.array([part["abs_error"].sum() / count, 100 * part["covered"].sum() / count, part["pinball"].sum() / count])


days = len(pooled_days)
rng = np.random.default_rng(21)
everyone = np.arange(days)
observed_pooled, observed_period = metrics(pooled_days, everyone), metrics(period_days, everyone)
draws_pooled, draws_period = [], []
for _ in range(2000):
    chosen = rng.integers(0, days, days)
    draws_pooled.append(metrics(pooled_days, chosen))
    draws_period.append(metrics(period_days, chosen))
draws_pooled, draws_period = np.array(draws_pooled), np.array(draws_period)

print(f"test trips {len(test)}, test days {days}, training trips: pooled {len(train_pooled)}, two periods {len(train_period)}")
for index, name in enumerate(["typical time: average error (minutes)", "safe time: share within it (%, target 90)", "safe time: pinball loss"]):
    difference = draws_period[:, index] - draws_pooled[:, index]
    low, high = np.percentile(difference, [2.5, 97.5])
    print(f"  {name}")
    print(f"     pooled {observed_pooled[index]:6.2f} | two periods {observed_period[index]:6.2f} | "
          f"two periods minus pooled {observed_period[index] - observed_pooled[index]:+.2f} ({low:+.2f} to {high:+.2f})")
