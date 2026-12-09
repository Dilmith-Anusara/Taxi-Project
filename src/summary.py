"""Build the baseline table: the typical time and the safe time to JFK for each pickup zone, day type and hour.
Run from the repo root, after src/clean.py:  python src/summary.py 2025

Reads  data/processed/trips_<year>.parquet and data/processed/zones.parquet
Writes data/processed/summary_<year>.parquet  (one row for each period, pickup zone, day type and hour)

The rules of the table (levels, minimum sizes, the cautious safe time, the guard, the 95% range) are in src/baseline.py.
Two periods are built separately: January-February and March-December (month handling).
Holidays are left out: the table gives no answer on a holiday.
"""

import sys
import duckdb
import numpy as np
import pandas as pd

import baseline

data_year = sys.argv[1] if len(sys.argv) > 1 else "2025"
if not (data_year.isdigit() and len(data_year) == 4):
    raise SystemExit(f"the year must have four digits, for example 2025, not {data_year}")
print("year", data_year)

# ---------------------------------------------------------------- 1. read
con = duckdb.connect()
trips = con.sql(f"""
  SELECT month(t.tpep_pickup_datetime) AS month,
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

print("trips used (weekday and weekend):", len(trips), "| zones in the table:", len(zones))

# ---------------------------------------------------------------- 2. build the table, one period at a time
rng = np.random.default_rng(2026)
pieces = []
for period in ("Jan-Feb", "Mar-Dec"):
    data = trips[trips["period"] == period]
    print(f"{period}: {len(data)} trips")
    pieces.append(baseline.build_table(data, zones, period, rng=rng, with_ranges=True))

summary = pd.concat(pieces, ignore_index=True)
summary["typical_trips"] = summary["typical_trips"].astype(int)
summary["safe_trips"] = summary["safe_trips"].astype(int)
summary["buffer_minutes"] = summary["safe_minutes"] - summary["typical_minutes"]
summary["fallback_used"] = (summary["typical_level"] != "zone x hour") | (~summary["safe_level"].str.startswith("zone x block"))
summary = summary.rename(columns={"zone": "pickup_zone_id", "zone_name": "pickup_zone"})
summary = summary[[
    "period", "pickup_zone_id", "pickup_zone", "borough", "day_type", "hour", "block",
    "typical_minutes", "typical_trips", "typical_level",
    "safe_minutes", "safe_low", "safe_high", "safe_trips", "safe_level",
    "buffer_minutes", "guard_applied", "fallback_used",
]].sort_values(["period", "pickup_zone_id", "day_type", "hour"]).reset_index(drop=True)

# ---------------------------------------------------------------- 3. checks
expected_rows = 2 * len(zones) * 2 * 24
if len(summary) != expected_rows:
    raise SystemExit(f"summary, expected {expected_rows} rows, found {len(summary)}")
if summary[["typical_minutes", "safe_minutes"]].isna().any().any():
    raise SystemExit("summary, some rows have no typical or safe time")
if (summary["buffer_minutes"] < 0).any():
    raise SystemExit(f"summary, {(summary['buffer_minutes'] < 0).sum()} rows have a typical time above the safe time")

# ---------------------------------------------------------------- 4. save and report
path = f"data/processed/summary_{data_year}.parquet"
con.register("summary", summary)
con.sql(f"COPY summary TO '{path}' (FORMAT PARQUET)")
rows_in_file = con.sql(f"SELECT count(*) FROM read_parquet('{path}')").fetchone()[0]
if rows_in_file != len(summary):
    raise SystemExit(f"summary, the file holds {rows_in_file} rows, the table {len(summary)}")

print()
print("summary table saved:", path, "| rows", rows_in_file)
print("rows = 2 periods x", len(zones), "zones x 2 day types x 24 hours")
print()
print("typical time, level of the answer (share of rows):")
print((100 * summary["typical_level"].value_counts(normalize=True)).round(1).to_string())
print()
print("safe time, level of the answer (share of rows):")
print((100 * summary["safe_level"].value_counts(normalize=True)).round(1).to_string())
print()
print("rows where the guard raised the safe time:", int(summary["guard_applied"].sum()),
      "| rows that used any fallback:", int(summary["fallback_used"].sum()))
print("buffer in minutes: lowest %.1f, median %.1f, highest %.1f" % (
    summary["buffer_minutes"].min(), summary["buffer_minutes"].median(), summary["buffer_minutes"].max()))
print("checks passed")
