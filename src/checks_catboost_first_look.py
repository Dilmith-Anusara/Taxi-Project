"""First look at CatBoost, April to August 2025 only (project-brief.md, 2026-12-15).

Inputs: the pickup zone as a CATEGORY, the pickup hour and weekend. Not the zone's usual time.
One model gives both numbers: the typical time (50%) and the safe time (90%), by pinball loss.

This is a look, not a search: settings are CatBoost's usual starting values. The model is fitted with
800 trees and then scored after 100, 200, 400 and 800 trees, to see where the scores level off.
September to December is not used.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import time

import duckdb
import mlflow
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool

pd.set_option('display.width', 250)

TEST_MONTHS = [4, 5, 6, 7, 8]
INPUTS = ['zone', 'hour', 'is_weekend']
TREE_COUNTS = [100, 200, 400, 800]
SETTINGS = {'loss_function': 'MultiQuantile:alpha=0.5,0.9', 'iterations': max(TREE_COUNTS),
            'learning_rate': 0.1, 'depth': 6, 'random_seed': 1, 'verbose': 0, 'allow_writing_files': False}
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']

con = duckdb.connect()


# ---- 1. read the trips, and the saved answers of the table, linear model and tuned forest ----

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
  SELECT fold, day, zone, duration_minutes,
         table_typical, table_safe, interaction_typical, interaction_safe,
         forest_tuned_typical, forest_tuned_safe
  FROM read_parquet('data/processed/model_forest_predictions_2025.parquet')
""").df()

# the test trips are the same as for the other models: zones never seen in training are left out
FOLD_QUERY = """
  WITH seen_zones AS (
    SELECT DISTINCT zone FROM trips WHERE month >= 3 AND month < $test_month
  )
  SELECT t.month, t.hour, t.is_weekend, t.zone, t.duration_minutes
  FROM trips AS t
  JOIN seen_zones AS s ON s.zone = t.zone
  WHERE t.month >= 3 AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""


# ---- 2. fit one CatBoost per test month, and answer after different numbers of trees ----

parts = []
for test_month in TEST_MONTHS:
    start_time = time.time()
    data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
    train = data[data['month'] < test_month]
    test = data[data['month'] == test_month]

    fold = saved[saved['fold'] == test_month].copy()
    same_trips = (len(fold) == len(test)
                  and (fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                  and (fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
    if not same_trips:
        raise SystemExit(f"month {test_month}: not the same test trips as the other models")

    model = CatBoostRegressor(**SETTINGS)
    model.fit(Pool(train[INPUTS], train['duration_minutes'], cat_features=['zone']))
    test_pool = Pool(test[INPUTS], cat_features=['zone'])

    for trees in TREE_COUNTS:
        answers = model.predict(test_pool, ntree_end=trees)       # columns: 50% and 90%
        typical, safe = answers[:, 0], answers[:, 1]
        crossed = typical > safe
        fold[f'catboost_{trees}_typical'] = typical
        fold[f'catboost_{trees}_safe'] = np.maximum(safe, typical)    # a safe time below the typical is raised to it
        fold[f'catboost_{trees}_crossed'] = crossed

    parts.append(fold)
    print("test month", test_month, "| training trips", len(train), "| test trips", len(test),
          "| seconds", round(time.time() - start_time), flush=True)

predictions = pd.concat(parts, ignore_index=True)
print()
print("trips where the safe time had to be raised to the typical time:")
print({trees: int(predictions[f'catboost_{trees}_crossed'].sum()) for trees in TREE_COUNTS},
      "of", len(predictions))


# ---- 3. score every model on the same trips, added up by day (SQL) ----

answer_columns = {'table': ('table_typical', 'table_safe'),
                  'linear': ('interaction_typical', 'interaction_safe'),
                  'forest_tuned': ('forest_tuned_typical', 'forest_tuned_safe')}
for trees in TREE_COUNTS:
    answer_columns[f'catboost_{trees}'] = (f'catboost_{trees}_typical', f'catboost_{trees}_safe')

long_parts = []
for model, (typical_column, safe_column) in answer_columns.items():
    part = predictions[['day', 'duration_minutes']].copy()
    part['model'] = model
    part['typical'] = predictions[typical_column]
    part['safe'] = predictions[safe_column]
    long_parts.append(part)
con.register('all_answers', pd.concat(long_parts, ignore_index=True))

by_day = con.sql("""
  SELECT model, day,
         count(*) AS trips,
         sum(abs(duration_minutes - typical)) AS typical_error,
         sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                  ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
         sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
         sum(safe) AS safe_minutes
  FROM all_answers
  GROUP BY model, day
  ORDER BY model, day
""").df()


# ---- 4. values, and gaps with 95% ranges from redrawing whole days (Python) ----

totals = {model: by_day[by_day['model'] == model].reset_index(drop=True) for model in answer_columns}
trips = totals['table']['trips'].to_numpy()
# 1000 pretend periods: pick the days at random, with repeats. The same picks for every comparison.
chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))

values = pd.DataFrame({model: [totals[model][score].sum() / trips.sum() for score in SCORES]
                       for model in answer_columns}, index=SCORES)
print()
print("April to August | trips", int(trips.sum()), "| days", len(trips))
print(values.round(3).to_string())

gap_rows = []
for trees in TREE_COUNTS:
    for other in ['forest_tuned', 'linear', 'table']:
        for score in SCORES:
            change = totals[f'catboost_{trees}'][score].to_numpy() - totals[other][score].to_numpy()
            low, high = np.quantile(change[chosen].sum(axis=1) / trips[chosen].sum(axis=1), [0.025, 0.975])
            gap_rows.append({'trees': trees, 'minus': other, 'metric': score,
                             'gap': change.sum() / trips.sum(), 'low': low, 'high': high})
gaps = pd.DataFrame(gap_rows)

for other in ['forest_tuned', 'linear', 'table']:
    print()
    print("CatBoost minus", other, "(below zero = CatBoost is lower)")
    table = gaps[gaps['minus'] == other].copy()
    table['gap (95% range)'] = [f"{g:+.3f} ({l:+.3f} to {h:+.3f})" for g, l, h in zip(table['gap'], table['low'], table['high'])]
    print(table.pivot(index='metric', columns='trees', values='gap (95% range)').loc[SCORES].to_string())


# ---- 5. save and record ----

predictions.to_parquet('data/processed/catboost_first_look_predictions_2025.parquet', index=False)
gaps.to_parquet('data/processed/catboost_first_look_gaps_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
for trees in TREE_COUNTS:
    with mlflow.start_run(run_name=f'catboost_first_look | {trees} trees | April to August'):
        mlflow.log_param('model', 'catboost_first_look')
        mlflow.log_param('scope', 'April to August')
        mlflow.log_param('inputs', 'zone (category), pickup hour, weekend')
        mlflow.log_param('trips', int(trips.sum()))
        for setting, value in SETTINGS.items():
            mlflow.log_param(setting, value)
        mlflow.log_param('trees_used', trees)
        for score in SCORES:
            mlflow.log_metric(score, float(values.loc[score, f'catboost_{trees}']))
print()
print("saved: catboost_first_look_predictions and gaps | MLflow: logged", len(TREE_COUNTS), "runs")
