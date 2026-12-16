"""Does another bagging method change the scores? One Extra Trees fit, April to August 2025 only.

Extra Trees is a random forest where each split threshold is chosen at random instead of searched for,
and each tree sees all the training trips (no bootstrap sample). Everything else is as in the tuned
forest (try 30 of the Optuna search): same inputs, same settings, target as a logarithm.

Bar, the same as the search used (project-brief.md): Extra Trees counts as better only if its pinball is
lower than the tuned forest's by more than 0.01 and its typical error is not higher by more than 0.01,
both over the whole 95% range. Nothing is replaced by this check; a pass would be brought back as a decision.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import pickle
import time

import duckdb
import mlflow
import numpy as np
import pandas as pd
from quantile_forest import ExtraTreesQuantileRegressor

TEST_MONTHS = [4, 5, 6, 7, 8]
INPUTS = ['usual_minutes', 'hour', 'is_weekend']
SETTINGS = {'n_estimators': 130, 'min_samples_leaf': 33, 'max_features': 2,
            'max_depth': 12, 'max_samples_leaf': 8, 'random_state': 1}      # try 30
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
MARGIN = 0.01

con = duckdb.connect()


# ---- 1. read the trips, and the tuned forest's saved answers ----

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
  SELECT fold, day, zone, duration_minutes, forest_tuned_typical, forest_tuned_safe
  FROM read_parquet('data/processed/model_forest_predictions_2025.parquet')
""").df()


# ---- 2. fit Extra Trees, one test month at a time ----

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

    fold = saved[saved['fold'] == test_month].copy()
    same_trips = (len(fold) == len(test)
                  and (fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                  and (fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
    if not same_trips:
        raise SystemExit(f"month {test_month}: not the same test trips as the tuned forest")

    start_time = time.time()
    forest = ExtraTreesQuantileRegressor(**SETTINGS)
    forest.fit(train[INPUTS], np.log(train['duration_minutes']))
    answers = np.exp(forest.predict(test[INPUTS], quantiles=[0.5, 0.9]))      # back to minutes
    if (answers[:, 0] > answers[:, 1]).any():
        raise SystemExit(f"month {test_month}: a typical time is above its safe time")

    fold['extra_typical'] = answers[:, 0]
    fold['extra_safe'] = answers[:, 1]
    parts.append(fold)
    print("fitted test month", test_month, "| seconds", round(time.time() - start_time), flush=True)

    if test_month == TEST_MONTHS[-1]:
        model_mb = len(pickle.dumps(forest)) / 1e6          # the August forest, as in the search

predictions = pd.concat(parts, ignore_index=True)


# ---- 3. score both by day (SQL), then compare with 95% ranges (Python) ----

con.register('predictions', predictions)
by_day = con.sql("""
  WITH answers AS (
    SELECT 'tuned_forest' AS model, day, duration_minutes, forest_tuned_typical AS typical, forest_tuned_safe AS safe
    FROM predictions
    UNION ALL
    SELECT 'extra_trees', day, duration_minutes, extra_typical, extra_safe
    FROM predictions
  )
  SELECT model, day,
         count(*) AS trips,
         sum(abs(duration_minutes - typical)) AS typical_error,
         sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                  ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
         sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
         sum(safe) AS safe_minutes
  FROM answers
  GROUP BY model, day
  ORDER BY model, day
""").df()

tuned = by_day[by_day['model'] == 'tuned_forest'].reset_index(drop=True)
extra = by_day[by_day['model'] == 'extra_trees'].reset_index(drop=True)
trips = tuned['trips'].to_numpy()
# 1000 pretend periods: pick the days at random, with repeats
chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))

rows = []
for score in SCORES:
    old = tuned[score].to_numpy()
    new = extra[score].to_numpy()
    low, high = np.quantile((new - old)[chosen].sum(axis=1) / trips[chosen].sum(axis=1), [0.025, 0.975])
    rows.append({'metric': score, 'tuned_forest': old.sum() / trips.sum(), 'extra_trees': new.sum() / trips.sum(),
                 'difference': (new - old).sum() / trips.sum(), 'low': low, 'high': high})
result = pd.DataFrame(rows)

print()
print("April to August | trips", int(trips.sum()), "| days", len(trips))
print(result.round(3).to_string(index=False))
print("model size, August forest (MB): extra trees", round(model_mb, 1), "| tuned forest 21.0")

overall = result.set_index('metric')
better = bool(overall.loc['pinball', 'high'] < -MARGIN and overall.loc['typical_error', 'high'] <= MARGIN)
print()
print("RESULT: Extra Trees", "clears" if better else "does not clear", "the bar over the tuned forest")


# ---- 4. save and record ----

result.assign(trips=int(trips.sum()), days=len(trips)).to_parquet(
    'data/processed/extra_trees_comparison_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
with mlflow.start_run(run_name='extra_trees | April to August'):
    mlflow.log_param('model', 'extra_trees')
    mlflow.log_param('scope', 'April to August')
    mlflow.log_param('target', 'logarithm of minutes')
    mlflow.log_param('trips', int(trips.sum()))
    for setting, value in SETTINGS.items():
        mlflow.log_param(setting, value)
    for score in SCORES:
        mlflow.log_metric(score, float(overall.loc[score, 'extra_trees']))
        mlflow.log_metric(score + '_minus_tuned_forest', float(overall.loc[score, 'difference']))
    mlflow.log_metric('model_mb', model_mb)
print("saved: extra_trees_comparison_2025.parquet | MLflow: logged 1 run")
