"""Compare one month's inputs with the training months. Run from the repo root: python src/input_report.py 2026 9"""

import os
import sys

os.environ["DO_NOT_TRACK"] = "1"

import duckdb
from evidently import DataDefinition, Dataset, Report
from evidently.presets import DataDriftPreset

if len(sys.argv) != 3 or not (sys.argv[1].isdigit() and sys.argv[2].isdigit()):
  raise SystemExit("Give the year and the month, for example: python src/input_report.py 2026 9")

year = int(sys.argv[1])
month = int(sys.argv[2])

def read_inputs(year, first_month, last_month):
  return duckdb.sql(f"""
    SELECT CAST(PULocationID AS VARCHAR) AS zone,
           hour(tpep_pickup_datetime) AS hour,
           day_type
    FROM read_parquet('data/processed/trips_{year}.parquet')
    WHERE month(tpep_pickup_datetime) BETWEEN {first_month} AND {last_month}
      AND day_type IN ('weekday', 'weekend')
  """).df()

training = read_inputs(2025, 3, 12)
current = read_inputs(year, month, month)

if len(current) == 0:
  raise SystemExit(f"No trips found for {year}-{month:02d}")

print(f"training trips {len(training)} | trips in {year}-{month:02d}: {len(current)}")

columns = DataDefinition(
  categorical_columns=["zone", "day_type"],
  numerical_columns=["hour"],
)
training_data = Dataset.from_pandas(training, data_definition=columns)
current_data = Dataset.from_pandas(current, data_definition=columns)

report = Report([DataDriftPreset()]).run(current_data, training_data)

for metric in report.dict()["metrics"]:
  print(metric["metric_name"], "->", metric["value"])

path = f"data/processed/input_report_{year}-{month:02d}.html"
report.save_html(path)
print(f"saved to {path}")