"""Minimum group size for the baseline table (stage 5). Run from the repo root: python src/checks_min_group_size.py

Layout as decided on 2026-12-02: the typical time by zone x day type x hour (then block, borough, city);
the safe time by zone x day type x block (then borough, city). Built from March to September 2025
(the March-December period), tested on October to December 2025. Holiday trips are left out.
Reads data/processed/; changes nothing.
"""

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

QUANTILE = 0.9
SIZES = [20, 30, 50, 100, 200]
REFERENCE_SIZE = 30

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

train = trips[(trips["month"] >= 3) & (trips["month"] <= 9)]
test = trips[trips["month"] >= 10].copy()
print("training trips:", len(train), "| test trips:", len(test), "| test days:", test["day"].nunique())

typical_levels = [
    ("zone x hour", ["zone", "day_type", "hour"]),
    ("zone x block", ["zone", "day_type", "block"]),
    ("borough x block", ["borough", "day_type", "block"]),
    ("city x block", ["day_type", "block"]),
]
safe_levels = [
    ("zone x block", ["zone", "day_type", "block"]),
    ("borough x block", ["borough", "day_type", "block"]),
    ("city x block", ["day_type", "block"]),
]


def make_table(keys):
    grouped = train.groupby(keys)["duration_minutes"]
    return pd.DataFrame({"n": grouped.size(), "median": grouped.median(), "p90": grouped.quantile(QUANTILE)}).reset_index()


tables = {name: make_table(keys) for name, keys in {**dict(typical_levels), **dict(safe_levels)}.items()}


def answer(levels, column, min_trips):
    result = pd.Series(np.nan, index=test.index)
    level_used = pd.Series(-1, index=test.index)
    for number, (name, keys) in enumerate(levels):
        merged = test[keys].merge(tables[name], on=keys, how="left")
        merged.index = test.index
        usable = result.isna() & (merged["n"] >= min_trips)
        result[usable] = merged.loc[usable, column]
        level_used[usable] = number
    return result, level_used


# ---------------------------------------------------------------- 1
print()
print("=" * 78)
print("1. ACCURACY ON LATER TRIPS FOR EACH MINIMUM SIZE (differences against size %d; whole days resampled)" % REFERENCE_SIZE)
print("=" * 78)

days = np.sort(test["day"].unique())
day_index = test["day"].map({d: i for i, d in enumerate(days)}).to_numpy()


def per_day(values):
    sums = np.zeros(len(days))
    np.add.at(sums, day_index, values)
    return sums


trips_per_day = per_day(np.ones(len(test)))
actual = test["duration_minutes"]

typical_rows, safe_rows = {}, {}
for size in SIZES:
    median, median_level = answer(typical_levels, "median", size)
    p90, p90_level = answer(safe_levels, "p90", size)
    gap = actual - p90
    typical_rows[size] = {
        "error": per_day((actual - median).abs().to_numpy()),
        "hour_level": per_day((median_level == 0).astype(float).to_numpy()),
    }
    safe_rows[size] = {
        "pinball": per_day(np.where(gap >= 0, QUANTILE * gap, (1 - QUANTILE) * (-gap))),
        "covered": per_day((actual <= p90).astype(float).to_numpy()),
        "zone_level": per_day((p90_level == 0).astype(float).to_numpy()),
    }


def ratio(series, chosen):
    return series[chosen].sum() / trips_per_day[chosen].sum()


rng = np.random.default_rng(31)
draws = [rng.integers(0, len(days), len(days)) for _ in range(2000)]
everyone = np.arange(len(days))


def report(label, series_by_size, key, scale=1.0, decimals=2):
    base = series_by_size[REFERENCE_SIZE][key]
    out = []
    for size in SIZES:
        series = series_by_size[size][key]
        value = scale * ratio(series, everyone)
        if size == REFERENCE_SIZE:
            out.append(f"{value:{8}.{decimals}f}   (reference)")
        else:
            differences = np.array([scale * (ratio(series, chosen) - ratio(base, chosen)) for chosen in draws])
            low, high = np.percentile(differences, [2.5, 97.5])
            out.append(f"{value:{8}.{decimals}f}   {scale * (ratio(series, everyone) - ratio(base, everyone)):+.{decimals}f} ({low:+.{decimals}f} to {high:+.{decimals}f})")
    print(label)
    for size, text in zip(SIZES, out):
        print(f"   size {size:>3}: {text}")


report("typical time: average error (minutes)", typical_rows, "error")
report("typical time: share of test trips answered from an hour group (%)", typical_rows, "hour_level", scale=100, decimals=1)
report("safe time: share of trips within it (%, target 90)", safe_rows, "covered", scale=100, decimals=2)
report("safe time: pinball loss (lower is better)", safe_rows, "pinball")
report("safe time: share of test trips answered from a zone-block group (%)", safe_rows, "zone_level", scale=100, decimals=1)

# ---------------------------------------------------------------- 1b
print()
print("=" * 78)
print("1b. CAN THE TYPICAL TIME BE ABOVE THE SAFE TIME? (typical time size 30; safe time size 30 or 100)")
print("=" * 78)

typical_30, _ = answer(typical_levels, "median", 30)
for safe_size in (30, 100):
    safe_value, safe_level = answer(safe_levels, "p90", safe_size)
    buffer_minutes = safe_value - typical_30
    negative = buffer_minutes < 0
    print(f"safe time size {safe_size}: trips with a typical time above the safe time: {int(negative.sum())} "
          f"({100 * negative.mean():.2f}% of {len(test)}); lowest buffer {buffer_minutes.min():.1f} minutes; "
          f"1st percentile {buffer_minutes.quantile(0.01):.1f}")
    if negative.any():
        worst = test.loc[negative].assign(level=safe_level[negative].map(lambda i: safe_levels[i][0]),
                                          buffer=buffer_minutes[negative])
        print("   answered by:", worst["level"].value_counts().to_dict())
        print("   by zone, number of such trips (top 5):", worst["zone"].value_counts().head(5).to_dict())

# ---------------------------------------------------------------- 1c
print()
print("=" * 78)
print("1c. GUARD RULE B: THE LARGER OF THE BORough SAFE TIME AND THE ZONE'S OWN BLOCK SAFE TIME".replace("BORough", "BOROUGH"))
print("=" * 78)

safe_100, level_100 = answer(safe_levels, "p90", 100)
safe_30, level_30 = answer(safe_levels, "p90", 30)
zone_own = safe_30.where(level_30 == 0)          # the zone's own block figure, 30 or more trips
safe_guard = np.fmax(safe_100, zone_own)         # the larger of the two; empty values are ignored

typical_30, _ = answer(typical_levels, "median", 30)


def day_sums(safe_value):
    gap = actual - safe_value
    return {
        "covered": per_day((actual <= safe_value).astype(float).to_numpy()),
        "pinball": per_day(np.where(gap >= 0, QUANTILE * gap, (1 - QUANTILE) * (-gap))),
        "safe": per_day(safe_value.to_numpy()),
    }


rows = {"30 for the safe time": day_sums(safe_30), "100, no guard": day_sums(safe_100), "100, guard rule B": day_sums(safe_guard)}
base = rows["100, no guard"]
print(f"{'':<24}{'within it %':>12}{'pinball':>10}{'average safe time':>20}   difference from 100 without a guard")
for name, sums in rows.items():
    values = [100 * ratio(sums["covered"], everyone), ratio(sums["pinball"], everyone), ratio(sums["safe"], everyone)]
    text = f"{name:<24}{values[0]:>12.2f}{values[1]:>10.3f}{values[2]:>20.2f}"
    if name == "100, guard rule B":
        parts = []
        for key, scale, label in (("covered", 100, "within it"), ("pinball", 1, "pinball"), ("safe", 1, "safe time")):
            differences = np.array([scale * (ratio(sums[key], chosen) - ratio(base[key], chosen)) for chosen in draws])
            low, high = np.percentile(differences, [2.5, 97.5])
            parts.append(f"{label} {scale * (ratio(sums[key], everyone) - ratio(base[key], everyone)):+.2f} ({low:+.2f} to {high:+.2f})")
        text += "   " + "; ".join(parts)
    print(text)

changed = safe_guard > safe_100
print()
print(f"test trips whose safe time the guard changes: {int(changed.sum())} ({100 * changed.mean():.1f}%)")
print(f"  average rise for those trips: {(safe_guard - safe_100)[changed].mean():.1f} minutes; largest rise {(safe_guard - safe_100)[changed].max():.1f}")
buffer_guard = safe_guard - typical_30
print(f"trips with a typical time above the safe time: without the guard {int(((safe_100 - typical_30) < 0).sum())}, "
      f"with the guard {int((buffer_guard < 0).sum())}; lowest buffer with the guard {buffer_guard.min():.1f} minutes")

# ---------------------------------------------------------------- 2
print()
print("=" * 78)
print("2. HOW UNCERTAIN IS A FIGURE, BY GROUP SIZE? (bootstrap of the trips inside one group)")
print("=" * 78)

rng2 = np.random.default_rng(8)
bands = [(30, 49), (50, 99), (100, 199), (200, 499), (500, 10**9)]


def width(values, statistic):
    draws = []
    for _ in range(300):
        sample = rng2.choice(values, len(values))
        draws.append(np.percentile(sample, statistic))
    low, high = np.percentile(draws, [2.5, 97.5])
    return high - low


def band_table(keys, label):
    grouped = train.groupby(keys)["duration_minutes"]
    sizes = grouped.size()
    rows = []
    for low_n, high_n in bands:
        members = sizes[(sizes >= low_n) & (sizes <= high_n)]
        sample = members.sample(min(len(members), 80), random_state=1) if len(members) else members
        widths_median, widths_p90 = [], []
        for key in sample.index:
            values = grouped.get_group(key).to_numpy()
            widths_median.append(width(values, 50))
            widths_p90.append(width(values, 90))
        rows.append({
            "group size": f"{low_n}-{high_n}" if high_n < 10**9 else f"{low_n}+",
            "groups": len(members),
            "trips in them": int(members.sum()),
            "groups measured": len(sample),
            "width of the 95% range, median (minutes)": round(float(np.mean(widths_median)), 1) if widths_median else None,
            "width of the 95% range, 90th percentile (minutes)": round(float(np.mean(widths_p90)), 1) if widths_p90 else None,
        })
    print(label)
    print(pd.DataFrame(rows).to_string(index=False))


band_table(["zone", "day_type", "hour"], "zone x day type x hour groups (typical time), March to September")
print()
band_table(["zone", "day_type", "block"], "zone x day type x block groups (safe time), March to September")
