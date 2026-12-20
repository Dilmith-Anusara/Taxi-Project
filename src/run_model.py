import sys
import subprocess
from pathlib import Path

needed_files = [
  "data/processed/trips_2025.parquet",
  "data/processed/zones.parquet"
]

for file in needed_files:
  if not Path(file).exists():
    raise SystemExit(f"Stopped: {file} is missing. Run python src/run_all.py 2025 first")

steps = [
  "src/fit_final_model.py",
  "src/check_final_model.py"
]

for step in steps:
  print(f"Next step: python {step}")
  result = subprocess.run([sys.executable, step])

  if result.returncode != 0:
    raise SystemExit(f"Stopped: {step} failed with exit code {result.returncode}")

print("The final model is fitted, registered and checked")