"""CatBoost: one model for each quantile, instead of one model for both. April to August 2025 only.

The first look used one model that gave the typical time and the safe time together, so its trees were shared
between the two. Its typical error was clearly worse than the tuned forest's. Here the typical time (50%) and
the safe time (90%) each get their own model, with the same inputs and settings.

Question, set before looking: is the typical error lower than the one-model version's by more than 0.01 over
the whole 95% range, at the same number of trees? Pinball and the shares are reported beside it.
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
QUANTILES = {'typical': 0.5, 'safe': 0.9}
SETTINGS = {'iterations': max(TREE_COUNTS), 'learning_rate': 0.1, 'depth': 6,
            'random_seed': 1, 'verbose': 0, 'allow_writing_files': False}
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
MARGIN = 0.01

con = duckdb.connect()


# ---- 1. read the trips, and the answers saved by the first look (one model for both) ----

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
  SELECT *
  FROM read_parquet('data/processed/catboost_first_look_predictions_2025.parquet')
""").df()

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


# ---- 2. fit two models for each test month: one for the typical time, one for the safe time ----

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
        raise SystemExit(f"month {test_month}: not the same test trips as the first look")

    test_pool = Pool(test[INPUTS], cat_features=['zone'])
    for name, alpha in QUANTILES.items():
        model = CatBoostRegressor(loss_function=f'Quantile:alpha={alpha}', **SETTINGS)
        model.fit(Pool(train[INPUTS], train['duration_minutes'], cat_features=['zone']))
        for trees in TREE_COUNTS:
            fold[f'separate_{trees}_{name}'] = model.predict(test_pool, ntree_end=trees)

    for trees in TREE_COUNTS:
        typical = fold[f'separate_{trees}_typical']
        safe = fold[f'separate_{trees}_safe']
        fold[f'separate_{trees}_crossed'] = typical > safe
        fold[f'separate_{trees}_safe'] = np.maximum(safe, typical)    # raised to the typical time, as before

    parts.append(fold)
    print("test month", test_month, "| seconds", round(time.time() - start_time), flush=True)

predictions = pd.concat(parts, ignore_index=True)
print()
print("trips where the safe time had to be raised to the typical time:")
print({trees: int(predictions[f'separate_{trees}_crossed'].sum()) for trees in TREE_COUNTS},
      "of", len(predictions))


# ---- 3. score every version on the same trips, added up by day (SQL) ----

answer_columns = {'forest_tuned': ('forest_tuned_typical', 'forest_tuned_safe')}
for trees in TREE_COUNTS:
    answer_columns[f'one_model_{trees}'] = (f'catboost_{trees}_typical', f'catboost_{trees}_safe')
    answer_columns[f'separate_{trees}'] = (f'separate_{trees}_typical', f'separate_{trees}_safe')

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
trips = totals['forest_tuned']['trips'].to_numpy()
chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))


def gap(first, second, score):
    change = totals[first][score].to_numpy() - totals[second][score].to_numpy()
    low, high = np.quantile(change[chosen].sum(axis=1) / trips[chosen].sum(axis=1), [0.025, 0.975])
    return change.sum() / trips.sum(), low, high


values = pd.DataFrame({model: [totals[model][score].sum() / trips.sum() for score in SCORES]
                       for model in answer_columns}, index=SCORES)
print()
print("April to August | trips", int(trips.sum()), "| days", len(trips))
print(values.round(3).to_string())

gap_rows = []
for trees in TREE_COUNTS:
    for other_name, other in [('one_model', f'one_model_{trees}'), ('forest_tuned', 'forest_tuned')]:
        for score in SCORES:
            g, low, high = gap(f'separate_{trees}', other, score)
            gap_rows.append({'trees': trees, 'minus': other_name, 'metric': score, 'gap': g, 'low': low, 'high': high})
gaps = pd.DataFrame(gap_rows)

for other_name, title in [('one_model', 'one model for both'), ('forest_tuned', 'the tuned forest')]:
    print()
    print("SEPARATE models minus", title, "(below zero = separate is lower)")
    table = gaps[gaps['minus'] == other_name].copy()
    table['text'] = [f"{g:+.3f} ({l:+.3f} to {h:+.3f})" for g, l, h in zip(table['gap'], table['low'], table['high'])]
    print(table.pivot(index='metric', columns='trees', values='text').loc[SCORES].to_string())

fixed = gaps[(gaps['minus'] == 'one_model') & (gaps['metric'] == 'typical_error') & (gaps['high'] < -MARGIN)]
print()
print("RESULT: typical error lower by more than", MARGIN, "over the whole range at tree counts:",
      list(fixed['trees']) if len(fixed) else "none")


# ---- 5. save and record ----

predictions.to_parquet('data/processed/catboost_separate_predictions_2025.parquet', index=False)
gaps.to_parquet('data/processed/catboost_separate_gaps_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
for trees in TREE_COUNTS:
    with mlflow.start_run(run_name=f'catboost_separate | {trees} trees | April to August'):
        mlflow.log_param('model', 'catboost_separate')
        mlflow.log_param('scope', 'April to August')
        mlflow.log_param('inputs', 'zone (category), pickup hour, weekend')
        mlflow.log_param('trips', int(trips.sum()))
        mlflow.log_param('trees_used', trees)
        for setting, value in SETTINGS.items():
            mlflow.log_param(setting, value)
        for score in SCORES:
            mlflow.log_metric(score, float(values.loc[score, f'separate_{trees}']))
print()
print("saved: catboost_separate_predictions and gaps | MLflow: logged", len(TREE_COUNTS), "runs")
