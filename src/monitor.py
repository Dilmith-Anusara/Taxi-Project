"""Check the final model on one month of real trips. Run from the repo root: python src/monitor.py 2026 9"""

import sys
from pathlib import Path

import duckdb
import mlflow
import mlflow.pyfunc
import pandas as pd
from mlflow import MlflowClient

from measures import measures, measure_ranges, share_status, error_status

if len(sys.argv) != 3 or not (sys.argv[1].isdigit() and sys.argv[2].isdigit()):
  raise SystemExit("Give the year and the month, for example: python src/monitor.py 2026 9")

year = int(sys.argv[1])
month = int(sys.argv[2])

con = duckdb.connect()

trips = con.sql(f"""
  SELECT CAST(tpep_pickup_datetime AS DATE) AS day,
         PULocationID AS zone,
         hour(tpep_pickup_datetime) AS hour,
         CASE WHEN day_type = 'weekend' THEN 1 ELSE 0 END AS is_weekend,
         duration_minutes
  FROM read_parquet('data/processed/trips_{year}.parquet')
  WHERE month(tpep_pickup_datetime) = {month}
    AND day_type IN ('weekday', 'weekend')
  ORDER BY tpep_pickup_datetime, PULocationID, duration_minutes
""").df()

if len(trips) == 0:
  raise SystemExit(f"No trips found for {year}-{month:02d}")

print(f"month {year}-{month:02d} | trips {len(trips)} | days {trips['day'].nunique()}")

mlflow.set_tracking_uri("sqlite:///mlflow.db")
model = mlflow.pyfunc.load_model("models:/jfk_travel_time@champion")
version = MlflowClient().get_model_version_by_alias("jfk_travel_time", "champion").version

known_zones = model.unwrap_python_model().zone_table.index
is_known = trips["zone"].isin(known_zones)
left_out = len(trips) - is_known.sum()
trips = trips[is_known].reset_index(drop=True)
print(f"model version {version} | trips left out, zone unknown to the model: {left_out}")

answers = model.predict(trips[["zone", "hour", "is_weekend"]])
trips["typical_minutes"] = answers["typical_minutes"]
trips["safe_minutes"] = answers["safe_minutes"]

result = measures(trips)
low, high = measure_ranges(trips)
for name in result:
  print(f"{name:<18} {result[name]:6.2f} ({low[name]:.2f} to {high[name]:.2f})")

print("share within safe:", share_status(result["share_within_safe"]))
print("average error:", error_status(result["average_error"]))

row = {
  "month": f"{year}-{month:02d}",
  "trips": len(trips),
  "days": trips["day"].nunique(),
  "trips_left_out": left_out,
  "model_version": version,
}
for name in result:
  row[name] = result[name]
  row[name + "_low"] = low[name]
  row[name + "_high"] = high[name]
row["share_status"] = share_status(result["share_within_safe"])
row["error_status"] = error_status(result["average_error"])

table = pd.DataFrame([row])
path = Path("data/processed/monitoring.csv")
if path.exists():
  old = pd.read_csv(path)
  old = old[old["month"] != row["month"]]
  table = pd.concat([old, table])
table.sort_values("month").to_csv(path, index=False)
print(f"saved to {path}")
