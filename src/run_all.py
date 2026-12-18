import sys
import subprocess
from pathlib import Path

if len(sys.argv) < 2:
  raise SystemExit("Give the year, for example: python src/run_all.py 2025")

year = sys.argv[1]

if not (year.isdigit() and len(year) == 4):
  raise SystemExit(f"The year must have four digits, for example 2025, not {year}")

print("Running the pipeline for year", year)

print("Running the tests first")
test_result = subprocess.run([sys.executable, "-m", "pytest"])

if test_result.returncode != 0:
  raise SystemExit(f"Stopped: the tests failed with exit code {test_result.returncode}")

steps = [
  "src/clean.py",
  "src/summary.py",
  "src/score_baseline.py"
]

expected_files = {
  "src/clean.py": [
    f"data/processed/trips_{year}.parquet",
    "data/processed/zones.parquet",
    f"data/processed/dates_{year}.parquet",
    f"data/processed/cleaning_log_{year}.parquet"
  ],
  "src/summary.py": [
    f"data/processed/summary_{year}.parquet"
  ],
  "src/score_baseline.py": [
    f"data/processed/baseline_scores_{year}.parquet"
  ]
}

for step in steps:
  files = expected_files[step]

  for file in files:
    Path(file).unlink(missing_ok=True)

  print(f"Next step: python {step} {year}")
  result = subprocess.run([sys.executable, step, year])

  if result.returncode != 0:
    raise SystemExit(f"Stopped: {step} failed with exit code {result.returncode}")

  for file in files:
    if not Path(file).exists():
      raise SystemExit(f"Stopped: {step} finished but did not write {file}")

print("All steps finished for year", year)
