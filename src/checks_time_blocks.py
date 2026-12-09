"""Checks on the draft time blocks (stage 5). Run from the repo root: python src/checks_time_blocks.py

Reads data/processed/trips_2025.parquet (made by src/clean.py). Changes nothing.
Holiday trips are left out, because holidays are their own day type.
Rules from the brief (2026-11-25): a gap of more than 10 minutes counts as different;
a group needs 30 trips for the median and 50 trips for the safe time (90th percentile).
"""

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

GAP = 10
MIN_TRIPS = {"median_minutes": 30, "p90_minutes": 50}

con = duckdb.connect()

hourly = con.sql("""
  SELECT month(tpep_pickup_datetime) AS month,
    day_type,
    hour(tpep_pickup_datetime) AS hour,
    count(*) AS trips,
    median(duration_minutes) AS median_minutes,
    quantile_cont(duration_minutes, 0.9) AS p90_minutes
  FROM read_parquet('data/processed/trips_2025.parquet')
  WHERE day_type IN ('weekday', 'weekend')
  GROUP BY ALL
""").df()

hourly_pooled = con.sql("""
  SELECT day_type,
    hour(tpep_pickup_datetime) AS hour,
    count(*) AS trips,
    median(duration_minutes) AS median_minutes,
    quantile_cont(duration_minutes, 0.9) AS p90_minutes
  FROM read_parquet('data/processed/trips_2025.parquet')
  WHERE day_type IN ('weekday', 'weekend')
  GROUP BY ALL
""").df()

print("trips used (weekday and weekend):", int(hourly["trips"].sum()))
print("hourly groups (month x day type x hour):", len(hourly))


# ---------------------------------------------------------------- 1
print()
print("=" * 70)
print("1. DOES EACH MONTH HAVE THE HOURLY PATTERN OF MAY (AND OF THE MIDDLE MONTH)?")
print("=" * 70)

for statistic, label in (("median_minutes", "typical time (median)"), ("p90_minutes", "safe time (90th percentile)")):
    minimum = MIN_TRIPS[statistic]
    usable = hourly[hourly["trips"] >= minimum].copy()

    # Against May
    may = usable[usable["month"] == 5][["day_type", "hour", statistic]].rename(columns={statistic: "may"})
    against_may = usable[usable["month"] != 5].merge(may, on=["day_type", "hour"])
    against_may["gap"] = against_may[statistic] - against_may["may"]
    against_may["outside"] = against_may["gap"].abs() > GAP

    # Against the middle month: the middle value of the monthly figures for that hour and day type
    middle = usable.groupby(["day_type", "hour"])[statistic].median().rename("middle").reset_index()
    against_middle = usable.merge(middle, on=["day_type", "hour"])
    against_middle["gap"] = against_middle[statistic] - against_middle["middle"]
    against_middle["outside"] = against_middle["gap"].abs() > GAP

    print()
    print(f"{label}, groups with {minimum}+ trips")
    print(f"  against May:          {len(against_may)} groups compared, "
          f"{int(against_may['outside'].sum())} outside, "
          f"of which faster than May {int((against_may['outside'] & (against_may['gap'] < 0)).sum())}, "
          f"slower {int((against_may['outside'] & (against_may['gap'] > 0)).sum())}")
    print(f"  against middle month: {len(against_middle)} groups compared, "
          f"{int(against_middle['outside'].sum())} outside, "
          f"of which faster {int((against_middle['outside'] & (against_middle['gap'] < 0)).sum())}, "
          f"slower {int((against_middle['outside'] & (against_middle['gap'] > 0)).sum())}")

    by_month = pd.DataFrame({
        "vs May: outside": against_may.groupby("month")["outside"].sum(),
        "vs May: compared": against_may.groupby("month")["outside"].count(),
        "vs middle: outside": against_middle.groupby("month")["outside"].sum(),
        "vs middle: compared": against_middle.groupby("month")["outside"].count(),
    }).fillna(0).astype(int)
    print(by_month.to_string())

    by_daytype = against_may.groupby("day_type")["outside"].agg(["sum", "count"])
    print("  against May, by day type (outside, compared):",
          {name: (int(row["sum"]), int(row["count"])) for name, row in by_daytype.iterrows()})


# ---------------------------------------------------------------- 2
print()
print("=" * 70)
print("2. DO THE HOURS INSIDE EACH DRAFT BLOCK BEHAVE ALIKE?")
print("=" * 70)

blocks = {
    "weekday": [(0, 4), (5, 6), (7, 11), (12, 13), (14, 17), (18, 19), (20, 23)],
    "weekend": [(0, 9), (10, 11), (12, 17), (18, 20), (21, 23)],
}


def block_label(day_type, hour):
    for start, end in blocks[day_type]:
        if start <= hour <= end:
            return f"{start:02d}-{end:02d}"


def spread_table(table, group_columns):
    """For each block, the range (highest minus lowest) of the hourly figures inside the block."""
    table = table.copy()
    table["block"] = [block_label(d, h) for d, h in zip(table["day_type"], table["hour"])]
    rows = []
    for statistic in ("median_minutes", "p90_minutes"):
        usable = table[table["trips"] >= MIN_TRIPS[statistic]]
        grouped = usable.groupby(group_columns + ["block"])[statistic]
        spread = (grouped.max() - grouped.min()).rename("range")
        hours = grouped.count().rename("hours")
        result = pd.concat([spread, hours], axis=1).reset_index()
        result = result[result["hours"] >= 2]
        result["statistic"] = statistic
        rows.append(result)
    return pd.concat(rows)


pooled_spread = spread_table(hourly_pooled, ["day_type"])
print()
print("whole year pooled: range of the hourly figures inside each block (minutes)")
print(pooled_spread.pivot_table(index=["day_type", "block"], columns="statistic", values="range").round(1).to_string())

monthly_spread = spread_table(hourly, ["month", "day_type"])
monthly_spread["outside"] = monthly_spread["range"] > GAP

print()
print("each month: blocks with two or more usable hours, and blocks whose hours differ by more than 10 minutes")
for statistic, label in (("median_minutes", "typical time"), ("p90_minutes", "safe time")):
    part = monthly_spread[monthly_spread["statistic"] == statistic]
    print(f"  {label}: {len(part)} month-blocks examined, {int(part['outside'].sum())} outside")

summary = (
    monthly_spread.groupby(["day_type", "block", "statistic"])["outside"].sum()
    .unstack("statistic").fillna(0).astype(int)
)
counts = monthly_spread[monthly_spread["statistic"] == "p90_minutes"].groupby(["day_type", "block"])["outside"].count()
summary["months examined (safe time)"] = counts
print()
print("number of months (out of 12) in which the hours of a block differ by more than 10 minutes:")
print(summary.to_string())

worst = monthly_spread[monthly_spread["outside"]].sort_values("range", ascending=False).head(10)
print()
print("the ten largest ranges inside a block:")
print(worst[["month", "day_type", "block", "statistic", "hours", "range"]].round(1).to_string(index=False))

excluded = hourly[(hourly["trips"] < MIN_TRIPS["p90_minutes"])]
print()
print("hourly groups with fewer than 50 trips (left out of the safe time check):", len(excluded),
      "of", len(hourly), "| weekday:", int((excluded['day_type'] == 'weekday').sum()),
      "| weekend:", int((excluded['day_type'] == 'weekend').sum()))
