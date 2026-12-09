import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import time
import duckdb
import mlflow
import numpy as np
import pandas as pd
import statsmodels.api as sm

import baseline

# 1. read the 2025 trips (weekdays and weekends, no holidays)
con = duckdb.connect()
trips = con.sql("""
  SELECT month(t.tpep_pickup_datetime) AS month,
         CAST(t.tpep_pickup_datetime AS DATE) AS day,
         hour(t.tpep_pickup_datetime) AS hour,
         t.PULocationID AS zone,
         z.Borough AS borough,
         t.day_type,
         t.high_fare,
         t.duration_minutes
  FROM read_parquet('data/processed/trips_2025.parquet') AS t
  JOIN read_parquet('data/processed/zones.parquet') AS z
    ON z.LocationID = t.PULocationID
  WHERE t.day_type IN ('weekday', 'weekend')
  ORDER BY t.tpep_pickup_datetime, t.PULocationID, t.duration_minutes
""").df()

# 2. add the time block of each trip (the table needs it)
block_names = []
for day_type, hour in zip(trips['day_type'], trips['hour']):
    block_names.append(baseline.block_label(day_type, hour))
trips['block'] = block_names

# 3. the zones the table covers (cleaning removed zones 264 and 265)
zones = con.sql("""
  SELECT LocationID AS zone, Zone AS zone_name, Borough AS borough
  FROM read_parquet('data/processed/zones.parquet')
  WHERE LocationID NOT IN (264, 265)
""").df()
print("trips read:", len(trips), "| zones for the table:", len(zones))


# 4. turn zone, hour and day type into 0/1 columns
def make_inputs(frame, zone_list, hour_list):
    zone = pd.Categorical(frame['zone'], categories=zone_list)
    hour = pd.Categorical(frame['hour'], categories=hour_list)
    day_type = pd.Categorical(frame['day_type'], categories=['weekday', 'weekend'])

    zone_columns = pd.get_dummies(zone, prefix='zone', drop_first=True)
    hour_columns = pd.get_dummies(hour, prefix='hour', drop_first=True)
    day_columns = pd.get_dummies(day_type, prefix='day_type', drop_first=True)

    inputs = pd.concat([zone_columns, hour_columns, day_columns], axis=1)
    inputs = inputs.astype(float)
    inputs.index = frame.index
    inputs = sm.add_constant(inputs, has_constant='add')
    return inputs


# 5. go through the folds: fit the linear models, build the table, keep every answer
test_months = [2, 4, 5, 6, 7, 8, 9, 10, 11, 12]
headline_months = [9, 10, 11, 12]

fold_predictions = []

for test_month in test_months:
    start_time = time.time()

    if test_month == 2:
        first_train_month = 1
        period_name = 'Jan-Feb'
    else:
        first_train_month = 3
        period_name = 'Mar-Dec'

    is_training = (trips['month'] >= first_train_month) & (trips['month'] < test_month)
    train = trips[is_training]
    test = trips[trips['month'] == test_month]

    # leave out test trips from a zone the model never saw (decision of 2026-12-06)
    zone_is_known = test['zone'].isin(train['zone'])
    trips_left_out = len(test) - zone_is_known.sum()
    test = test[zone_is_known].copy()

    # the linear models, fitted on the logarithm of the duration
    zone_list = sorted(train['zone'].unique())
    hour_list = sorted(train['hour'].unique())
    x_train = make_inputs(train, zone_list, hour_list)
    x_test = make_inputs(test, zone_list, hour_list)

    log_minutes = np.log(train['duration_minutes'])
    typical_model = sm.QuantReg(log_minutes, x_train).fit(q=0.5, max_iter=1000)
    safe_model = sm.QuantReg(log_minutes, x_train).fit(q=0.9, max_iter=1000)

    test['fold'] = test_month
    test['linear_typical'] = np.exp(typical_model.predict(x_test))
    test['linear_safe'] = np.exp(safe_model.predict(x_test))

    # the table, built from the same training trips, and its answer for each test trip
    table = baseline.build_table(train, zones, period_name, with_ranges=False)
    table_answers = table[['zone', 'day_type', 'hour', 'typical_minutes', 'safe_minutes']]
    table_answers = table_answers.rename(columns={'typical_minutes': 'table_typical',
                                                  'safe_minutes': 'table_safe'})
    test = test.merge(table_answers, on=['zone', 'day_type', 'hour'], how='left')

    if test['table_typical'].isna().any() or test['table_safe'].isna().any():
        raise SystemExit("some test trips have no answer in the table")

    test['training_trips'] = len(train)
    test['left_out'] = trips_left_out
    fold_predictions.append(test)

    print("test month", test_month,
          "| training trips", len(train),
          "| test trips", len(test),
          "| left out", trips_left_out,
          "| seconds", round(time.time() - start_time))

# 6. stack the folds into one table
predictions = pd.concat(fold_predictions, ignore_index=True)
print("predictions kept:", len(predictions))


# 7. score every trip for one model
def score_each_trip(real_minutes, typical_answer, safe_answer):
    typical_answer = np.array(typical_answer)
    safe_answer = np.array(safe_answer)

    # how far the typical time is from the real time, in minutes
    typical_error = np.abs(real_minutes - typical_answer)

    # 100 if the trip finished within the safe time, 0 if it did not
    within_safe_pct = np.zeros(len(real_minutes))
    finished_in_time = real_minutes <= safe_answer
    within_safe_pct[finished_in_time] = 100

    # pinball: each minute too short costs 0.9, each minute too long costs 0.1
    minutes_over = real_minutes - safe_answer
    trip_was_longer = minutes_over > 0
    trip_was_shorter = minutes_over <= 0
    pinball = np.zeros(len(real_minutes))
    pinball[trip_was_longer] = 0.9 * minutes_over[trip_was_longer]
    pinball[trip_was_shorter] = 0.1 * -minutes_over[trip_was_shorter]

    scores = pd.DataFrame()
    scores['typical_error'] = typical_error
    scores['within_safe_pct'] = within_safe_pct
    scores['safe_minutes'] = safe_answer
    scores['pinball'] = pinball
    return scores


# 8. compare the linear model with the table, with a 95% range from resampling whole days
score_names = ['typical_error', 'within_safe_pct', 'safe_minutes', 'pinball']


def compare_models(frame):
    real_minutes = frame['duration_minutes'].to_numpy()
    table_scores = score_each_trip(real_minutes, frame['table_typical'], frame['table_safe'])
    linear_scores = score_each_trip(real_minutes, frame['linear_typical'], frame['linear_safe'])

    day_of_trip = frame['day'].to_numpy()
    table_scores['day'] = day_of_trip
    linear_scores['day'] = day_of_trip

    # for each day: add up each score, and count the trips
    table_by_day = table_scores.groupby('day')[score_names].sum()
    linear_by_day = linear_scores.groupby('day')[score_names].sum()
    trips_by_day = table_scores.groupby('day').size()
    number_of_days = len(trips_by_day)

    # 1000 pretend months: pick the days at random, with repeats
    random_numbers = np.random.default_rng(1)
    differences = []
    for repeat in range(1000):
        chosen_days = random_numbers.integers(0, number_of_days, number_of_days)
        chosen_trips = trips_by_day.iloc[chosen_days].sum()

        table_average = table_by_day.iloc[chosen_days].sum() / chosen_trips
        linear_average = linear_by_day.iloc[chosen_days].sum() / chosen_trips

        differences.append(linear_average - table_average)
    differences = pd.DataFrame(differences)

    result = pd.DataFrame()
    result['table'] = table_scores[score_names].mean()
    result['linear'] = linear_scores[score_names].mean()
    result['difference'] = result['linear'] - result['table']
    result['low'] = differences.quantile(0.025)
    result['high'] = differences.quantile(0.975)
    result.index.name = 'metric'
    return result


# 9. compare in every test month, and on the headline months (September to December)
all_results = []

for test_month in test_months:
    part = predictions[predictions['fold'] == test_month]
    result = compare_models(part)
    result['scope'] = 'test month ' + str(test_month)
    result['trips'] = len(part)
    result['days'] = part['day'].nunique()
    all_results.append(result)

    print()
    print("test month", test_month, "| trips", len(part), "| days", part['day'].nunique())
    print(result[['table', 'linear', 'difference', 'low', 'high']].round(2))

headline_part = predictions[predictions['fold'].isin(headline_months)]
headline_result = compare_models(headline_part)
headline_result['scope'] = 'headline Sep-Dec'
headline_result['trips'] = len(headline_part)
headline_result['days'] = headline_part['day'].nunique()
all_results.append(headline_result)

print()
print("HEADLINE, September to December | trips", len(headline_part), "| days", headline_part['day'].nunique())
print(headline_result[['table', 'linear', 'difference', 'low', 'high']].round(2))

# 10. save the predictions and the scores, so they can be used without fitting again
scores = pd.concat(all_results).reset_index()

con.register('predictions_to_save', predictions)
con.sql("COPY predictions_to_save TO 'data/processed/model_linear_predictions_2025.parquet' (FORMAT PARQUET)")
con.register('scores_to_save', scores)
con.sql("COPY scores_to_save TO 'data/processed/model_linear_scores_2025.parquet' (FORMAT PARQUET)")

rows_predictions = con.sql("SELECT count(*) FROM read_parquet('data/processed/model_linear_predictions_2025.parquet')").fetchone()[0]
rows_scores = con.sql("SELECT count(*) FROM read_parquet('data/processed/model_linear_scores_2025.parquet')").fetchone()[0]
if rows_predictions != len(predictions) or rows_scores != len(scores):
    raise SystemExit("a saved file does not hold the rows of its table")
print()
print("saved: predictions", rows_predictions, "rows | scores", rows_scores, "rows")

# 11. record every model and scope as a run in MLflow
mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')


def log_run(model_name, one_result):
    scope = one_result['scope'].iloc[0]
    if model_name == 'table':
        model_description = 'table of medians and 90th percentiles (baseline)'
    else:
        model_description = 'linear quantile regression on the logarithm of the duration'

    with mlflow.start_run(run_name=model_name + ' | ' + scope):
        mlflow.log_param('model', model_name)
        mlflow.log_param('description', model_description)
        mlflow.log_param('scope', scope)
        mlflow.log_param('inputs', 'pickup zone, pickup hour, day type')
        mlflow.log_param('trips', int(one_result['trips'].iloc[0]))
        mlflow.log_param('days', int(one_result['days'].iloc[0]))

        for score_name in score_names:
            mlflow.log_metric(score_name, float(one_result.loc[score_name, model_name]))

        if model_name == 'linear':
            for score_name in score_names:
                mlflow.log_metric(score_name + '_minus_table', float(one_result.loc[score_name, 'difference']))
                mlflow.log_metric(score_name + '_minus_table_low', float(one_result.loc[score_name, 'low']))
                mlflow.log_metric(score_name + '_minus_table_high', float(one_result.loc[score_name, 'high']))


for one_result in all_results:
    log_run('table', one_result)
    log_run('linear', one_result)

print("MLflow: logged", 2 * len(all_results), "runs")