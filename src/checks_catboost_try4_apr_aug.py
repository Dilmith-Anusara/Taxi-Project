"""Fit CatBoost try 4 again on the April to August folds and save its answers (stage 6).

The search kept only each try's scores by day, not its answers, and the group checks need the answers.
Check before anything else: the scores of this fit must match the scores the search gave try 4
(typical error 7.678, pinball 2.137). The September to December answers were saved by
checks_optuna_catboost_winner.py.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import duckdb
import mlflow
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool

TEST_MONTHS = [4, 5, 6, 7, 8]
SCOPE = 'April to August'
INPUTS = ['zone', 'usual_minutes', 'hour', 'is_weekend']
TRY_4 = {'depth': 4, 'learning_rate': 0.04733939941273726, 'iterations': 850, 'l2_leaf_reg': 26.93021084326522}
SAME_AS_SEARCH = 1e-4        # how close the scores must be to count as the same fit

con = duckdb.connect()


# ---- 1. read the trips, and the answers saved earlier (to line the test trips up) ----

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
  FROM read_parquet('data/processed/model_forest_predictions_2025.parquet')
""").df()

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


# ---- 2. fit try 4 once for each test month ----

parts = []
for test_month in TEST_MONTHS:
    data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
    train = data[data['month'] < test_month]
    test = data[data['month'] == test_month].reset_index(drop=True)

    fold = saved[saved['fold'] == test_month].reset_index(drop=True)
    same_trips = (len(fold) == len(test)
                  and (fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                  and (fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
    if not same_trips:
        raise SystemExit(f"month {test_month}: not the same test trips as the earlier models")

    model = CatBoostRegressor(loss_function='MultiQuantile:alpha=0.5,0.9',
                              iterations=TRY_4['iterations'], learning_rate=TRY_4['learning_rate'],
                              depth=TRY_4['depth'], l2_leaf_reg=TRY_4['l2_leaf_reg'],
                              random_seed=1, verbose=0, allow_writing_files=False)
    model.fit(Pool(train[INPUTS], np.log(train['duration_minutes']), cat_features=['zone']))
    answers = np.exp(model.predict(Pool(test[INPUTS], cat_features=['zone'])))      # back to minutes

    fold['try_4_typical'] = answers[:, 0]
    fold['try_4_safe'] = np.maximum(answers[:, 1], answers[:, 0])    # a safe time below the typical time is raised to it
    parts.append(fold)
    print("fitted test month", test_month, flush=True)

predictions = pd.concat(parts, ignore_index=True)


# ---- 3. scores, and the check against the search ----

def scores_of(typical, safe, duration):
    pinball = np.where(duration > safe, 0.9 * (duration - safe), 0.1 * (safe - duration))
    return {'typical_error': np.abs(duration - typical).mean(),
            'pinball': pinball.mean(),
            'within_safe_pct': 100 * (duration <= safe).mean(),
            'safe_minutes': safe.mean()}


duration = predictions['duration_minutes'].to_numpy()
refit = scores_of(predictions['try_4_typical'].to_numpy(), predictions['try_4_safe'].to_numpy(), duration)
forest = scores_of(predictions['forest_tuned_typical'].to_numpy(), predictions['forest_tuned_safe'].to_numpy(), duration)

search = pd.read_parquet('data/processed/optuna_catboost_tries_2025.parquet')
search_try_4 = search[search['try'] == 4].iloc[0]

print()
print(SCOPE, "| trips", len(predictions), "| days", predictions['day'].nunique())
print()
print(pd.DataFrame({'try 4, this fit': refit, 'try 4, in the search': {'typical_error': search_try_4['typical_error'],
                                                                         'pinball': search_try_4['pinball']},
                    'tuned forest': forest}).round(6).to_string())

same = (abs(refit['typical_error'] - search_try_4['typical_error']) < SAME_AS_SEARCH
        and abs(refit['pinball'] - search_try_4['pinball']) < SAME_AS_SEARCH)
print()
print("CHECK:", "this fit matches the search's scores for try 4" if same
      else "this fit does NOT match the search's scores for try 4; do not use it")


# ---- 4. save and record ----

if same:
    predictions.to_parquet('data/processed/catboost_try4_apr_aug_predictions_2025.parquet', index=False)

    mlflow.set_tracking_uri('sqlite:///mlflow.db')
    mlflow.set_experiment('jfk-travel-time')
    with mlflow.start_run(run_name=f'catboost_try_4 | {SCOPE}'):
        mlflow.log_param('model', 'catboost_try_4')
        mlflow.log_param('scope', SCOPE)
        mlflow.log_param('trips', len(predictions))
        mlflow.log_param('inputs', 'zone and usual time')
        mlflow.log_param('target', 'logarithm')
        for setting, value in TRY_4.items():
            mlflow.log_param(setting, value)
        for metric, value in refit.items():
            mlflow.log_metric(metric, float(value))
    print()
    print("saved: catboost_try4_apr_aug_predictions_2025.parquet | MLflow: logged 1 run")
