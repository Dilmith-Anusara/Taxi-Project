"""The six monitoring measures for a set of trips, and their 95% ranges."""

import numpy as np
import pandas as pd

def measures(trips):
  error = trips["duration_minutes"] - trips["typical_minutes"]
  over_safe = trips["duration_minutes"] - trips["safe_minutes"]
  pinball = np.where(over_safe > 0, 0.9 * over_safe, -0.1 * over_safe)

  return {
    "share_within_safe": 100 * (over_safe <= 0).mean(),
    "average_error": error.abs().mean(),
    "median_error": error.median(),
    "share_slower": 100 * (error > 0).mean(),
    "average_safe": trips["safe_minutes"].mean(),
    "pinball": pinball.mean(),
  }

def measure_ranges(trips, resamples = 1000):
  rng = np.random.default_rng(1)
  rows_of_each_day = list(trips.groupby("day").indices.values())
  number_of_days = len(rows_of_each_day)

  results = []
  for _ in range(resamples):
    picked_days = rng.integers(0, number_of_days, number_of_days)
    picked_rows = np.concatenate([rows_of_each_day[day] for day in picked_days])
    results.append(measures(trips.iloc[picked_rows]))

  results = pd.DataFrame(results)
  return results.quantile(0.025), results.quantile(0.975)

def share_status(share):
  if share < 82:
    return "alarm"
  if share < 87:
    return "warning"
  return "OK"

def error_status(error):
  if error > 9.3:
    return "alarm"
  if error > 8.6:
    return "warning"
  return "OK"
