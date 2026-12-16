"""The CatBoost search winner (try 4) on September to December 2025, which the search never used.

Try 94, the try with the lowest pinball, is reported alongside, for information only
(project-brief.md, 2026-12-16). These months report the winner's scores; they are not used to
switch to another try.
Safety net, set before looking: try 4 is dropped if it is worse than the tuned forest by more
than 0.01 on typical error or pinball, over the whole 95% range.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import pickle

import duckdb
import mlflow
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool

pd.set_option('display.width', 250)

TEST_MONTHS = [9, 10, 11, 12]
SCOPE = 'September to December'
INPUTS = ['zone', 'usual_minutes', 'hour', 'is_weekend']      # both tries use the zone and its usual time
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
MARGIN = 0.01

# the two tries, copied from the search (optuna_catboost_tries_2025.parquet); both use the logarithm target
SEARCHED = {
    'try_4': {'depth': 4, 'learning_rate': 0.04733939941273726, 'iterations': 850,
              'l2_leaf_reg': 26.93021084326522},
    'try_94': {'depth': 5, 'learning_rate': 0.0464259179979492, 'iterations': 900,
               'l2_leaf_reg': 24.268159410075864},
}
MODELS = ['table', 'linear_interaction', 'forest_tuned', 'try_4', 'try_94']

con = duckdb.connect()


# ---- 1. read the trips, and the answers saved earlier (table, linear, tuned forest) ----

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


# ---- 2. fit the two CatBoost tries, one test month at a time ----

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
raised = {name: 0 for name in SEARCHED}       # trips whose safe time came out below the typical time
model_mb = {}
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

    for name, settings in SEARCHED.items():
        model = CatBoostRegressor(loss_function='MultiQuantile:alpha=0.5,0.9',
                                  iterations=settings['iterations'], learning_rate=settings['learning_rate'],
                                  depth=settings['depth'], l2_leaf_reg=settings['l2_leaf_reg'],
                                  random_seed=1, verbose=0, allow_writing_files=False)
        model.fit(Pool(train[INPUTS], np.log(train['duration_minutes']), cat_features=['zone']))
        answers = np.exp(model.predict(Pool(test[INPUTS], cat_features=['zone'])))    # back to minutes

        typical = answers[:, 0]
        safe = answers[:, 1]
        raised[name] += int((safe < typical).sum())
        fold[name + '_typical'] = typical
        fold[name + '_safe'] = np.maximum(safe, typical)       # a safe time below the typical time is raised to it

        if test_month == TEST_MONTHS[-1]:
            model_mb[name] = len(pickle.dumps(model)) / 1e6    # size of the December model

    parts.append(fold)
    print("fitted test month", test_month, flush=True)

predictions = pd.concat(parts, ignore_index=True)


# ---- 3. score every model on the same trips, added up by day (SQL) ----

answer_columns = {'table': 'table', 'linear_interaction': 'interaction', 'forest_tuned': 'forest_tuned',
                  'try_4': 'try_4', 'try_94': 'try_94'}
long_parts = []
for model, prefix in answer_columns.items():
    part = predictions[['fold', 'day', 'duration_minutes']].copy()
    part['model'] = model
    part['typical'] = predictions[prefix + '_typical']
    part['safe'] = predictions[prefix + '_safe']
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


# ---- 4. each model's scores, and the gaps, with 95% ranges from redrawing whole days ----

totals = {model: by_day[by_day['model'] == model].reset_index(drop=True) for model in MODELS}
for model in MODELS:
    if totals[model]['day'].tolist() != totals['forest_tuned']['day'].tolist():
        raise SystemExit(model + " was scored on different days from the tuned forest")
trips = totals['forest_tuned']['trips'].to_numpy()
# 1000 pretend periods: pick the days at random, with repeats. The same picks for every model.
chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))


def redraw(values):
    return values[chosen].sum(axis=1) / trips[chosen].sum(axis=1)


score_rows = []
for model in MODELS:
    for score in SCORES:
        values = totals[model][score].to_numpy()
        low, high = np.quantile(redraw(values), [0.025, 0.975])
        score_rows.append({'model': model, 'metric': score,
                           'value': values.sum() / trips.sum(), 'low': low, 'high': high})
scores = pd.DataFrame(score_rows)

gap_rows = []
for model, other in [('try_4', 'forest_tuned'), ('try_4', 'table'), ('try_4', 'linear_interaction'),
                     ('try_94', 'forest_tuned')]:
    for score in SCORES:
        change = totals[model][score].to_numpy() - totals[other][score].to_numpy()
        low, high = np.quantile(redraw(change), [0.025, 0.975])
        gap_rows.append({'comparison': model + ' minus ' + other, 'metric': score,
                         'gap': change.sum() / trips.sum(), 'low': low, 'high': high})
gaps = pd.DataFrame(gap_rows)

print()
print(SCOPE, "| trips", int(trips.sum()), "| days", len(trips))
print()
print("each model")
print(scores.pivot(index='metric', columns='model', values='value').loc[SCORES, MODELS].round(3).to_string())
print()
print("gaps with 95% ranges (below zero = the first one is lower)")
print(gaps.round(3).to_string(index=False))
print()
print("December model size (MB):", {name: round(mb, 2) for name, mb in model_mb.items()})
print("trips where the safe time was raised to the typical time:", raised)

# safety net: "worse by more than the margin" means even the low end of the range is above it
against_forest = gaps[gaps['comparison'] == 'try_4 minus forest_tuned'].set_index('metric')
worse = bool((against_forest.loc[['typical_error', 'pinball'], 'low'] > MARGIN).any())
print()
print("SAFETY NET:", "try 4 is clearly worse; the tuned forest stays" if worse
      else "try 4 is not clearly worse; it passes")


# ---- 5. save and record ----

predictions.to_parquet('data/processed/catboost_winner_predictions_2025.parquet', index=False)
gaps.assign(scope=SCOPE).to_parquet('data/processed/catboost_winner_gaps_2025.parquet', index=False)
scores.assign(scope=SCOPE).to_parquet('data/processed/catboost_winner_scores_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
for name, settings in SEARCHED.items():
    with mlflow.start_run(run_name=f'catboost_{name} | {SCOPE}'):
        mlflow.log_param('model', 'catboost_' + name)
        mlflow.log_param('scope', SCOPE)
        mlflow.log_param('trips', int(trips.sum()))
        mlflow.log_param('inputs', 'zone and usual time')
        mlflow.log_param('target', 'logarithm')
        for setting, value in settings.items():
            mlflow.log_param(setting, value)
        for row in scores[scores['model'] == name].itertuples():
            mlflow.log_metric(row.metric, float(row.value))
        mlflow.log_metric('model_mb', model_mb[name])
print()
print("saved: catboost_winner_predictions, gaps and scores | MLflow: logged", len(SEARCHED), "runs")
