"""The quantile regression forest (stage 6), tested on every month like the linear models.

Settings, each chosen on April to August 2025 (project-brief.md, 2026-12-10 to 2026-12-14):
inputs are the zone's usual time (from the training months only), the pickup hour and weekend;
100 trees, smallest box 30, at most 10 trips kept from each box in each tree.

September to December are the headline: none of these settings was chosen on those months.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import time

import duckdb
import mlflow
import numpy as np
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)

TEST_MONTHS = [2, 4, 5, 6, 7, 8, 9, 10, 11, 12]
HEADLINE_MONTHS = [9, 10, 11, 12]
INPUTS = ['usual_minutes', 'hour', 'is_weekend']
SETTINGS = {'n_estimators': 100, 'min_samples_leaf': 30, 'max_samples_leaf': 10, 'random_state': 1}
MODELS = ['table', 'linear_interaction', 'forest']
SCORES = ['typical_error', 'within_safe_pct', 'safe_minutes', 'pinball']

con = duckdb.connect()


# ---- 1. read the trips, and the table and linear_interaction answers saved earlier ----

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
         table_typical, table_safe, interaction_typical, interaction_safe
  FROM read_parquet('data/processed/model_linear_interaction_predictions_2025.parquet')
""").df()


# ---- 2. for each test month: add the zone's usual time, fit the forest, keep its answers ----

FOLD_QUERY = """
  WITH zone_usual AS (
    SELECT zone, median(duration_minutes) AS usual_minutes
    FROM trips
    WHERE month >= $first_train_month AND month < $test_month      -- training months only
    GROUP BY zone
  )
  SELECT t.month, t.hour, t.is_weekend, t.zone, t.duration_minutes, u.usual_minutes
  FROM trips AS t
  JOIN zone_usual AS u ON u.zone = t.zone                         -- drops zones not seen in training
  WHERE t.month >= $first_train_month AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""

fold_predictions = []

for test_month in TEST_MONTHS:
    start_time = time.time()
    first_train_month = 1 if test_month == 2 else 3     # January-February is its own period

    data = con.execute(FOLD_QUERY, {'first_train_month': first_train_month,
                                    'test_month': test_month}).df()
    train = data[data['month'] < test_month]
    test = data[data['month'] == test_month]

    # the saved rows of this month must be the same trips in the same order
    saved_fold = saved[saved['fold'] == test_month].copy()
    same_trips = (len(saved_fold) == len(test)
                  and (saved_fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                  and (saved_fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
    if not same_trips:
        raise SystemExit(f"month {test_month}: not the same test trips as the earlier models")

    forest = RandomForestQuantileRegressor(**SETTINGS)
    forest.fit(train[INPUTS], train['duration_minutes'])
    answers = forest.predict(test[INPUTS], quantiles=[0.5, 0.9])
    if (answers[:, 0] > answers[:, 1]).any():
        raise SystemExit(f"month {test_month}: a typical time is above its safe time")

    saved_fold['forest_typical'] = answers[:, 0]
    saved_fold['forest_safe'] = answers[:, 1]
    fold_predictions.append(saved_fold)

    print("test month", test_month,
          "| training trips", len(train),
          "| test trips", len(test),
          "| seconds", round(time.time() - start_time), flush=True)

predictions = pd.concat(fold_predictions, ignore_index=True)
print("predictions kept:", len(predictions))


# ---- 3. score every model on the same trips, added up by day (SQL) ----

answer_columns = {'table': ('table_typical', 'table_safe'),
                  'linear_interaction': ('interaction_typical', 'interaction_safe'),
                  'forest': ('forest_typical', 'forest_safe')}

parts = []
for model, (typical_column, safe_column) in answer_columns.items():
    part = predictions[['fold', 'day', 'duration_minutes']].copy()
    part['model'] = model
    part['typical'] = predictions[typical_column]
    part['safe'] = predictions[safe_column]
    parts.append(part)
con.register('all_answers', pd.concat(parts, ignore_index=True))

by_day = con.sql("""
  SELECT model, fold, day,
         count(*) AS trips,
         sum(abs(duration_minutes - typical)) AS typical_error,
         sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
         sum(safe) AS safe_minutes,
         sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                  ELSE 0.1 * (safe - duration_minutes) END) AS pinball
  FROM all_answers
  GROUP BY model, fold, day
  ORDER BY model, day
""").df()


# ---- 4. compare, with 95% ranges from redrawing whole days (Python) ----

def compare(months):
    """every model's scores on these months, and the forest minus each of the other two"""
    part = by_day[by_day['fold'].isin(months)]
    totals = {model: part[part['model'] == model].reset_index(drop=True) for model in MODELS}

    trips = totals['forest']['trips'].to_numpy()
    number_of_days = len(trips)
    # 1000 pretend months: pick the days at random, with repeats. The same picks for every model.
    chosen = np.random.default_rng(1).integers(0, number_of_days, size=(1000, number_of_days))

    result = pd.DataFrame(index=pd.Index(SCORES, name='metric'))
    redrawn = {}
    for model in MODELS:
        result[model] = [totals[model][score].sum() / trips.sum() for score in SCORES]
        redrawn[model] = {score: totals[model][score].to_numpy()[chosen].sum(axis=1) / trips[chosen].sum(axis=1)
                          for score in SCORES}
        result[model + '_low'] = [np.quantile(redrawn[model][score], 0.025) for score in SCORES]
        result[model + '_high'] = [np.quantile(redrawn[model][score], 0.975) for score in SCORES]

    for other in ['table', 'linear_interaction']:
        name = 'minus_' + other
        differences = [redrawn['forest'][score] - redrawn[other][score] for score in SCORES]
        result[name] = result['forest'] - result[other]
        result[name + '_low'] = [np.quantile(difference, 0.025) for difference in differences]
        result[name + '_high'] = [np.quantile(difference, 0.975) for difference in differences]

    result['trips'] = int(trips.sum())
    result['days'] = number_of_days
    return result


def show_differences(result):
    table = pd.DataFrame(index=result.index)
    for model in MODELS:
        table[model] = result[model].round(3)
    for other in ['table', 'linear_interaction']:
        name = 'minus_' + other
        table[name] = [f"{d:+.3f} ({low:+.3f} to {high:+.3f})"
                       for d, low, high in zip(result[name], result[name + '_low'], result[name + '_high'])]
    print(table.to_string())


all_results = []
for test_month in TEST_MONTHS:
    result = compare([test_month])
    result['scope'] = 'test month ' + str(test_month)
    all_results.append(result)
    print()
    print("test month", test_month, "| trips", result['trips'].iloc[0], "| days", result['days'].iloc[0])
    show_differences(result)

headline = compare(HEADLINE_MONTHS)
headline['scope'] = 'headline Sep-Dec'
all_results.append(headline)

print()
print("HEADLINE, September to December | trips", headline['trips'].iloc[0], "| days", headline['days'].iloc[0])
print()
print("each model, value (95% range)")
for score in SCORES:
    line = f"{score:16}"
    for model in MODELS:
        row = headline.loc[score]
        line += f" | {model} {row[model]:.3f} ({row[model + '_low']:.3f} to {row[model + '_high']:.3f})"
    print(line)
print()
print("forest minus the others (below zero = the forest is lower)")
show_differences(headline)


# ---- 5. save the answers and the scores ----

scores = pd.concat(all_results).reset_index()
predictions.to_parquet('data/processed/model_forest_predictions_2025.parquet', index=False)
scores.to_parquet('data/processed/model_forest_scores_2025.parquet', index=False)
print()
print("saved: predictions", len(predictions), "rows | scores", len(scores), "rows")


# ---- 6. record the runs in MLflow (the other two models were recorded by their own scripts) ----

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')

for one_result in all_results:
    scope = one_result['scope'].iloc[0]

    with mlflow.start_run(run_name='forest | ' + scope):
        mlflow.log_param('model', 'forest')
        mlflow.log_param('description', 'quantile regression forest on the zone usual time, hour and weekend')
        mlflow.log_param('scope', scope)
        mlflow.log_param('inputs', 'zone usual time, pickup hour, weekend')
        mlflow.log_param('trips', int(one_result['trips'].iloc[0]))
        mlflow.log_param('days', int(one_result['days'].iloc[0]))
        for setting, value in SETTINGS.items():
            mlflow.log_param(setting, value)

        for score in SCORES:
            mlflow.log_metric(score, float(one_result.loc[score, 'forest']))
            for other in ['table', 'linear_interaction']:
                name = 'minus_' + other
                mlflow.log_metric(score + '_' + name, float(one_result.loc[score, name]))
                mlflow.log_metric(score + '_' + name + '_low', float(one_result.loc[score, name + '_low']))
                mlflow.log_metric(score + '_' + name + '_high', float(one_result.loc[score, name + '_high']))

print("MLflow: logged", len(all_results), "runs")
