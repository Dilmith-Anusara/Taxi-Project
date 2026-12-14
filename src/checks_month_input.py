"""Does the pickup month help the forest? Tested on April to August 2025 (project-brief.md, 2026-12-14).

The forest with the month replaces the current forest only if it is better by more than 0.01
on both typical error and pinball, over the whole 95% range.

In a fold the test month is never in training, so a tree treats it like the latest training month.
A gain therefore means "recent months matter", not "seasons matter".
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import duckdb
import mlflow
import numpy as np
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor

TEST_MONTHS = [4, 5, 6, 7, 8]
INPUTS = ['usual_minutes', 'hour', 'is_weekend', 'month']      # the only change: month is added
SETTINGS = {'n_estimators': 100, 'min_samples_leaf': 30, 'max_samples_leaf': 10, 'random_state': 1}
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
MARGIN = 0.01

con = duckdb.connect()


# ---- 1. read the trips, and the current forest's saved answers ----

con.sql("""
  CREATE TABLE trips AS
  SELECT month(tpep_pickup_datetime) AS month,
         hour(tpep_pickup_datetime) AS hour,
         CASE WHEN day_type = 'weekend' THEN 1 ELSE 0 END AS is_weekend,
         PULocationID AS zone,
         duration_minutes,
         tpep_pickup_datetime AS pickup
  FROM read_parquet('data/processed/trips_2025.parquet')
  WHERE day_type IN ('weekday', 'weekend')
""")

saved = con.sql("""
  SELECT fold, day, zone, duration_minutes, forest_typical, forest_safe
  FROM read_parquet('data/processed/model_forest_predictions_2025.parquet')
""").df()


# ---- 2. fit the forest with the month, one test month at a time ----

FOLD_QUERY = """
  WITH zone_usual AS (
    SELECT zone, median(duration_minutes) AS usual_minutes
    FROM trips
    WHERE month >= 3 AND month < $test_month          -- training months only
    GROUP BY zone
  )
  SELECT t.month, t.hour, t.is_weekend, t.zone, t.duration_minutes, u.usual_minutes
  FROM trips AS t
  JOIN zone_usual AS u ON u.zone = t.zone
  WHERE t.month >= 3 AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""

parts = []
for test_month in TEST_MONTHS:
    data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
    train = data[data['month'] < test_month]
    test = data[data['month'] == test_month]

    current = saved[saved['fold'] == test_month].copy()
    same_trips = (len(current) == len(test)
                  and (current['zone'].to_numpy() == test['zone'].to_numpy()).all()
                  and (current['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
    if not same_trips:
        raise SystemExit(f"month {test_month}: not the same test trips as the current forest")

    forest = RandomForestQuantileRegressor(**SETTINGS)
    forest.fit(train[INPUTS], train['duration_minutes'])
    answers = forest.predict(test[INPUTS], quantiles=[0.5, 0.9])
    if (answers[:, 0] > answers[:, 1]).any():
        raise SystemExit(f"month {test_month}: a typical time is above its safe time")

    current['month_typical'] = answers[:, 0]
    current['month_safe'] = answers[:, 1]
    parts.append(current)
    print("fitted test month", test_month, flush=True)

predictions = pd.concat(parts, ignore_index=True)


# ---- 3. score both forests by day (SQL), then compare with 95% ranges (Python) ----

con.register('predictions', predictions)
by_day = con.sql("""
  WITH answers AS (
    SELECT 'current' AS model, fold, day, duration_minutes, forest_typical AS typical, forest_safe AS safe
    FROM predictions
    UNION ALL
    SELECT 'with_month', fold, day, duration_minutes, month_typical, month_safe
    FROM predictions
  )
  SELECT model, fold, day,
         count(*) AS trips,
         sum(abs(duration_minutes - typical)) AS typical_error,
         sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                  ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
         sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
         sum(safe) AS safe_minutes
  FROM answers
  GROUP BY model, fold, day
  ORDER BY model, day
""").df()


def compare(months):
    """both forests' scores on these months, and the gap (with month minus current)"""
    part = by_day[by_day['fold'].isin(months)]
    current = part[part['model'] == 'current'].reset_index(drop=True)
    with_month = part[part['model'] == 'with_month'].reset_index(drop=True)

    trips = current['trips'].to_numpy()
    # 1000 pretend months: pick the days at random, with repeats. The same picks for both forests.
    chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))

    rows = []
    for score in SCORES:
        old = current[score].to_numpy()
        new = with_month[score].to_numpy()
        differences = (new - old)[chosen].sum(axis=1) / trips[chosen].sum(axis=1)
        low, high = np.quantile(differences, [0.025, 0.975])
        rows.append({'metric': score,
                     'current': old.sum() / trips.sum(),
                     'with_month': new.sum() / trips.sum(),
                     'difference': (new - old).sum() / trips.sum(),
                     'low': low, 'high': high,
                     'trips': int(trips.sum()), 'days': len(trips)})
    return pd.DataFrame(rows)


results = []
for months, scope in [([m], f"test month {m}") for m in TEST_MONTHS] + [(TEST_MONTHS, 'April to August')]:
    result = compare(months)
    result.insert(0, 'scope', scope)
    results.append(result)
    print()
    print(scope, "| trips", result['trips'].iloc[0], "| days", result['days'].iloc[0])
    print(result[['metric', 'current', 'with_month', 'difference', 'low', 'high']].round(3).to_string(index=False))

overall = results[-1].set_index('metric')
passes = bool((overall.loc[['typical_error', 'pinball'], 'high'] < -MARGIN).all())
print()
print("RESULT: the month", "is kept" if passes else "is not kept",
      "(it must be better by more than 0.01 on both typical error and pinball)")


# ---- 4. save and record ----

pd.concat(results).to_parquet('data/processed/month_input_comparison_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
with mlflow.start_run(run_name='forest_month | April to August'):
    mlflow.log_param('model', 'forest_month')
    mlflow.log_param('inputs', 'zone usual time, pickup hour, weekend, month')
    mlflow.log_param('scope', 'April to August')
    mlflow.log_param('trips', int(overall['trips'].iloc[0]))
    mlflow.log_param('days', int(overall['days'].iloc[0]))
    mlflow.log_param('kept', passes)
    for setting, value in SETTINGS.items():
        mlflow.log_param(setting, value)
    for score in SCORES:
        mlflow.log_metric(score, float(overall.loc[score, 'with_month']))
        mlflow.log_metric(score + '_minus_forest', float(overall.loc[score, 'difference']))
        mlflow.log_metric(score + '_minus_forest_low', float(overall.loc[score, 'low']))
        mlflow.log_metric(score + '_minus_forest_high', float(overall.loc[score, 'high']))
print("saved: month_input_comparison_2025.parquet | MLflow: logged 1 run")
