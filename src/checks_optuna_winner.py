"""The Optuna search winner (try 30) on September to December 2025, which the search never used.

Try 78, the answer of the rule as first written, is reported alongside (project-brief.md, 2026-12-14).
These months report the winner's scores; they are not used to switch to another try.
Safety net, set before looking: try 30 is dropped if it is worse than the current forest by more
than 0.01 on typical error or pinball, over the whole 95% range.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import duckdb
import mlflow
import numpy as np
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor

pd.set_option('display.width', 250)

TEST_MONTHS = [9, 10, 11, 12]
SCOPE = 'September to December'
INPUTS = ['usual_minutes', 'hour', 'is_weekend']
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
MARGIN = 0.01

# the two searched forests; both were fitted and compared on April to August
SEARCHED = {
    'try_30': {'min_samples_leaf': 33, 'max_features': 2, 'max_depth': 12,
               'max_samples_leaf': 8, 'n_estimators': 130, 'target': 'logarithm'},
    'try_78': {'min_samples_leaf': 22, 'max_features': 1, 'max_depth': 10,
               'max_samples_leaf': 78, 'n_estimators': 160, 'target': 'minutes'},
}
MODELS = ['table', 'linear_interaction', 'current', 'try_30', 'try_78']

con = duckdb.connect()


# ---- 1. read the trips, and the answers saved earlier (table, linear, current forest) ----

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


# ---- 2. fit the two searched forests, one test month at a time ----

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
        raise SystemExit(f"month {test_month}: not the same test trips as the earlier models")

    for name, settings in SEARCHED.items():
        forest_settings = dict(settings)
        target_kind = forest_settings.pop('target')

        target = train['duration_minutes']
        if target_kind == 'logarithm':
            target = np.log(target)

        forest = RandomForestQuantileRegressor(**forest_settings, random_state=1)
        forest.fit(train[INPUTS], target)
        answers = forest.predict(test[INPUTS], quantiles=[0.5, 0.9])
        if target_kind == 'logarithm':
            answers = np.exp(answers)                   # back to minutes
        if (answers[:, 0] > answers[:, 1]).any():
            raise SystemExit(f"month {test_month}: a typical time is above its safe time")

        fold[name + '_typical'] = answers[:, 0]
        fold[name + '_safe'] = answers[:, 1]

    parts.append(fold)
    print("fitted test month", test_month, flush=True)

predictions = pd.concat(parts, ignore_index=True)


# ---- 3. score every model on the same trips, added up by day (SQL) ----

answer_columns = {'table': 'table', 'linear_interaction': 'interaction', 'current': 'forest',
                  'try_30': 'try_30', 'try_78': 'try_78'}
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
trips = totals['current']['trips'].to_numpy()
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
for model, other in [('try_30', 'current'), ('try_30', 'table'), ('try_30', 'linear_interaction'),
                     ('try_78', 'current')]:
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

# safety net: "worse by more than the margin" means even the low end of the range is above it
against_current = gaps[gaps['comparison'] == 'try_30 minus current'].set_index('metric')
worse = bool((against_current.loc[['typical_error', 'pinball'], 'low'] > MARGIN).any())
print()
print("SAFETY NET:", "try 30 is clearly worse; keep the current forest" if worse
      else "try 30 is not clearly worse; it replaces the current forest")


# ---- 5. save and record ----

predictions.to_parquet('data/processed/optuna_winner_predictions_2025.parquet', index=False)
gaps.assign(scope=SCOPE).to_parquet('data/processed/optuna_winner_gaps_2025.parquet', index=False)
scores.assign(scope=SCOPE).to_parquet('data/processed/optuna_winner_scores_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
for name, settings in SEARCHED.items():
    with mlflow.start_run(run_name=f'forest_{name} | {SCOPE}'):
        mlflow.log_param('model', 'forest_' + name)
        mlflow.log_param('scope', SCOPE)
        mlflow.log_param('trips', int(trips.sum()))
        for setting, value in settings.items():
            mlflow.log_param(setting, value)
        for row in scores[scores['model'] == name].itertuples():
            mlflow.log_metric(row.metric, float(row.value))
print()
print("saved: optuna_winner_predictions, gaps and scores | MLflow: logged", len(SEARCHED), "runs")
