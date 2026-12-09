"""Compare two layouts of the baseline table on later data (stage 5).
Run from the repo root: python src/checks_baseline_layouts.py

Layout A: group = pickup zone x day type x draft time block.
Layout C: group = pickup zone x day type x hour; where a group has too few trips,
          use the zone x day type x draft block instead.
Both fall back to the borough, then to the whole city, when a group is too small.

The tables are built from March to September 2025 (the March-December period, as decided on 2026-12-02;
set FIRST_TRAIN_MONTH to 1 for the whole year) and tested on October to December 2025
(a split by time). This is a temporary check inside 2025, not the decision on how to split the data.
Holiday trips are left out (their answer is still open). Reads data/processed/; changes nothing.
"""

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

FIRST_TRAIN_MONTH = 3
LAST_TRAIN_MONTH = 9
MIN_TRIPS_OPTIONS = [30, 100]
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
    t.duration_minutes
  FROM read_parquet('data/processed/trips_2025.parquet') AS t
  JOIN read_parquet('data/processed/zones.parquet') AS z
    ON z.LocationID = t.PULocationID
  WHERE t.day_type IN ('weekday', 'weekend')
""").df()
trips["block"] = [block_label(d, h) for d, h in zip(trips["day_type"], trips["hour"])]

train = trips[(trips["month"] >= FIRST_TRAIN_MONTH) & (trips["month"] <= LAST_TRAIN_MONTH)]
test = trips[trips["month"] > LAST_TRAIN_MONTH].copy()
print(f"training trips (months {FIRST_TRAIN_MONTH} to {LAST_TRAIN_MONTH}):", len(train))
print("test trips (October to December):", len(test), "| test days:", test["day"].nunique())

layouts = {
    "A: zone x block": [
        ("zone x day type x block", ["zone", "day_type", "block"]),
        ("borough x day type x block", ["borough", "day_type", "block"]),
        ("whole city x day type x block", ["day_type", "block"]),
    ],
    "C: zone x hour, then block": [
        ("zone x day type x hour", ["zone", "day_type", "hour"]),
        ("zone x day type x block", ["zone", "day_type", "block"]),
        ("borough x day type x block", ["borough", "day_type", "block"]),
        ("whole city x day type x block", ["day_type", "block"]),
    ],
}


def make_table(data, keys):
    grouped = data.groupby(keys)["duration_minutes"]
    table = pd.DataFrame({
        "n": grouped.size(),
        "median": grouped.median(),
        "p90": grouped.quantile(QUANTILE),
    })
    return table.reset_index()


def predict(levels, min_trips):
    predicted_median = pd.Series(np.nan, index=test.index)
    predicted_p90 = pd.Series(np.nan, index=test.index)
    level_used = pd.Series(-1, index=test.index)
    for level_number, (level_name, keys) in enumerate(levels):
        table = make_table(train, keys)
        merged = test[keys].merge(table, on=keys, how="left")
        merged.index = test.index
        usable = predicted_median.isna() & (merged["n"] >= min_trips)
        predicted_median[usable] = merged.loc[usable, "median"]
        predicted_p90[usable] = merged.loc[usable, "p90"]
        level_used[usable] = level_number
    return predicted_median, predicted_p90, level_used


def error_columns(actual, predicted_median, predicted_p90):
    gap = actual - predicted_p90
    pinball = np.where(gap >= 0, QUANTILE * gap, (1 - QUANTILE) * (-gap))
    return pd.DataFrame({
        "abs_error": (actual - predicted_median).abs(),
        "pinball": pinball,
        "covered": (actual <= predicted_p90).astype(float),
        "safe_minutes": predicted_p90,
        "typical_minutes": predicted_median,
    }, index=actual.index)


def per_day(errors):
    table = errors.copy()
    table["day"] = test["day"]
    table["trips"] = 1
    return table.groupby("day").sum()


results = {}
for min_trips in MIN_TRIPS_OPTIONS:
    print()
    print("=" * 70)
    print(f"MINIMUM GROUP SIZE {min_trips} TRIPS")
    print("=" * 70)
    for layout_name, levels in layouts.items():
        predicted_median, predicted_p90, level_used = predict(levels, min_trips)
        assert (level_used >= 0).all(), "a test trip got no answer"
        errors = error_columns(test["duration_minutes"], predicted_median, predicted_p90)
        results[(min_trips, layout_name)] = per_day(errors)

        shares = level_used.value_counts(normalize=True).sort_index()
        share_text = "; ".join(f"{levels[i][0]} {100 * shares.get(i, 0):.1f}%" for i in range(len(levels)))
        print(f"{layout_name}")
        print(f"  answered by: {share_text}")

    # Paired comparison by whole days
    a = results[(min_trips, "A: zone x block")]
    c = results[(min_trips, "C: zone x hour, then block")]
    days = len(a)
    rng = np.random.default_rng(11)

    def metrics(table, chosen):
        part = table.iloc[chosen]
        trips_count = part["trips"].sum()
        return np.array([
            part["abs_error"].sum() / trips_count,
            100 * part["covered"].sum() / trips_count,
            part["pinball"].sum() / trips_count,
            part["safe_minutes"].sum() / trips_count,
        ])

    everyone = np.arange(days)
    observed_a = metrics(a, everyone)
    observed_c = metrics(c, everyone)
    draws_a, draws_c = [], []
    for _ in range(2000):
        chosen = rng.integers(0, days, days)
        draws_a.append(metrics(a, chosen))
        draws_c.append(metrics(c, chosen))
    draws_a, draws_c = np.array(draws_a), np.array(draws_c)

    names = ["error of the typical time (mean absolute, minutes)",
             "safe time: share of trips within it (%, target 90)",
             "safe time: pinball loss (lower is better)",
             "safe time: average predicted (minutes)"]
    print()
    print(f"  test trips: {len(test)}, test days: {days} (95% ranges: 2,000 resamples of whole days)")
    for index, name in enumerate(names):
        low_a, high_a = np.percentile(draws_a[:, index], [2.5, 97.5])
        low_c, high_c = np.percentile(draws_c[:, index], [2.5, 97.5])
        difference = draws_c[:, index] - draws_a[:, index]
        low_d, high_d = np.percentile(difference, [2.5, 97.5])
        print(f"  {name}")
        print(f"     A {observed_a[index]:7.2f} ({low_a:.2f} to {high_a:.2f})   "
              f"C {observed_c[index]:7.2f} ({low_c:.2f} to {high_c:.2f})   "
              f"C minus A {observed_c[index] - observed_a[index]:+.2f} ({low_d:+.2f} to {high_d:+.2f})")

# The mixed choice: typical time from layout C (hour), safe time from layout A (block).
# The buffer (safe minus typical) must never be negative.
print()
print("=" * 70)
print("MIXED CHOICE: TYPICAL TIME FROM THE HOUR TABLE, SAFE TIME FROM THE BLOCK TABLE")
print("=" * 70)
for min_trips in MIN_TRIPS_OPTIONS:
    typical_c, _, _ = predict(layouts["C: zone x hour, then block"], min_trips)
    _, safe_a, _ = predict(layouts["A: zone x block"], min_trips)
    buffer_minutes = safe_a - typical_c
    negative = buffer_minutes < 0
    print(f"group size {min_trips}: test trips {len(test)}")
    print(f"  trips where the typical time is above the safe time: {int(negative.sum())} ({100 * negative.mean():.2f}%)")
    print(f"  buffer in minutes: lowest {buffer_minutes.min():.1f}, 1st percentile {buffer_minutes.quantile(0.01):.1f}, "
          f"median {buffer_minutes.median():.1f}")
    if negative.any():
        worst = test.loc[negative].assign(buffer=buffer_minutes[negative])
        print("  by day type and block, number of such trips:")
        print(worst.groupby(["day_type", "block"]).size().sort_values(ascending=False).head(5).to_string())

# How many groups does each layout have, and how many are usable?
print()
print("number of groups built from the training months (zone level):")
for layout_name, levels in layouts.items():
    table = make_table(train, levels[0][1])
    first_level_name = levels[0][0]
    print(f"  {layout_name}: {len(table)} groups of {first_level_name}; "
          f"with 30+ trips {int((table['n'] >= 30).sum())}, with 100+ trips {int((table['n'] >= 100).sum())}")
