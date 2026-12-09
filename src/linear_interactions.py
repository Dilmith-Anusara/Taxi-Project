import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import time
import duckdb
import mlflow
import numpy as np
import pandas as pd
import statsmodels.api as sm

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)

# 1. read the trips, and the answers saved by src/model_linear.py (table and first linear model)
con = duckdb.connect()
trips = con.sql("""
  SELECT month(tpep_pickup_datetime) AS month,
         hour(tpep_pickup_datetime) AS hour,
         PULocationID AS zone,
         day_type,
         duration_minutes
  FROM read_parquet('data/processed/trips_2025.parquet')
  WHERE day_type IN ('weekday', 'weekend')
  ORDER BY tpep_pickup_datetime, PULocationID, duration_minutes
""").df()

saved = con.sql("SELECT * FROM read_parquet('data/processed/model_linear_predictions_2025.parquet')").df()
print("trips read:", len(trips), "| saved answers:", len(saved))


# 2. the inputs: zone, hour and day type as 0/1 columns, plus a separate hour pattern for weekends
def make_inputs_interaction(frame, zone_list, hour_list):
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

    # one extra column for each hour except the first: 1 for a weekend trip in that hour, 0 otherwise
    weekend_hour_columns = pd.DataFrame(index=frame.index)
    is_weekend = frame['day_type'] == 'weekend'
    for hour_number in hour_list[1:]:
        is_this_hour = frame['hour'] == hour_number
        weekend_hour_columns['weekend_hour_' + str(hour_number)] = (is_weekend & is_this_hour).astype(float)

    return pd.concat([inputs, weekend_hour_columns], axis=1)


# 3. go through the same folds as the first script and fit the interaction model
test_months = [2, 4, 5, 6, 7, 8, 9, 10, 11, 12]
headline_months = [9, 10, 11, 12]

fold_predictions = []

for test_month in test_months:
    start_time = time.time()

    if test_month == 2:
        first_train_month = 1
    else:
        first_train_month = 3

    is_training = (trips['month'] >= first_train_month) & (trips['month'] < test_month)
    train = trips[is_training]
    test = trips[trips['month'] == test_month]

    # leave out test trips from a zone the model never saw (decision of 2026-12-06)
    zone_is_known = test['zone'].isin(train['zone'])
    test = test[zone_is_known]

    # the saved rows of this fold must be the same trips in the same order
    saved_fold = saved[saved['fold'] == test_month].copy()
    if len(saved_fold) != len(test):
        raise SystemExit("fold " + str(test_month) + ": a different number of trips than the saved answers")
    if not (saved_fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all():
        raise SystemExit("fold " + str(test_month) + ": different durations than the saved answers")
    if not (saved_fold['zone'].to_numpy() == test['zone'].to_numpy()).all():
        raise SystemExit("fold " + str(test_month) + ": different zones than the saved answers")

    zone_list = sorted(train['zone'].unique())
    hour_list = sorted(train['hour'].unique())
    x_train = make_inputs_interaction(train, zone_list, hour_list)
    x_test = make_inputs_interaction(test, zone_list, hour_list)

    # a column with no training trip cannot be fitted, so it is dropped (a weekend hour with no trips)
    empty_columns = x_train.columns[x_train.sum() == 0]
    x_train = x_train.drop(columns=empty_columns)
    x_test = x_test.drop(columns=empty_columns)

    log_minutes = np.log(train['duration_minutes'])
    typical_model = sm.QuantReg(log_minutes, x_train).fit(q=0.5, max_iter=1000)
    safe_model = sm.QuantReg(log_minutes, x_train).fit(q=0.9, max_iter=1000)

    # to_numpy keeps the answers in row order
    saved_fold['interaction_typical'] = np.exp(typical_model.predict(x_test)).to_numpy()
    saved_fold['interaction_safe'] = np.exp(safe_model.predict(x_test)).to_numpy()
    fold_predictions.append(saved_fold)

    print("test month", test_month,
          "| columns", x_train.shape[1],
          "| dropped", len(empty_columns),
          "| search steps", typical_model.iterations, "and", safe_model.iterations,
          "| seconds", round(time.time() - start_time))

predictions = pd.concat(fold_predictions, ignore_index=True)
print("predictions kept:", len(predictions))


# 4. score every trip for one model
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


# 5. compare the three models, with 95% ranges from resampling whole days
score_names = ['typical_error', 'within_safe_pct', 'safe_minutes', 'pinball']


def compare_models(frame):
    real_minutes = frame['duration_minutes'].to_numpy()
    table_scores = score_each_trip(real_minutes, frame['table_typical'], frame['table_safe'])
    linear_scores = score_each_trip(real_minutes, frame['linear_typical'], frame['linear_safe'])
    interaction_scores = score_each_trip(real_minutes, frame['interaction_typical'], frame['interaction_safe'])

    day_of_trip = frame['day'].to_numpy()
    table_scores['day'] = day_of_trip
    linear_scores['day'] = day_of_trip
    interaction_scores['day'] = day_of_trip

    # for each day: add up each score, and count the trips
    table_by_day = table_scores.groupby('day')[score_names].sum()
    linear_by_day = linear_scores.groupby('day')[score_names].sum()
    interaction_by_day = interaction_scores.groupby('day')[score_names].sum()
    trips_by_day = table_scores.groupby('day').size()
    number_of_days = len(trips_by_day)

    # 1000 pretend months: pick the days at random, with repeats
    random_numbers = np.random.default_rng(1)
    differences_from_table = []
    differences_from_linear = []
    for repeat in range(1000):
        chosen_days = random_numbers.integers(0, number_of_days, number_of_days)
        chosen_trips = trips_by_day.iloc[chosen_days].sum()

        table_average = table_by_day.iloc[chosen_days].sum() / chosen_trips
        linear_average = linear_by_day.iloc[chosen_days].sum() / chosen_trips
        interaction_average = interaction_by_day.iloc[chosen_days].sum() / chosen_trips

        differences_from_table.append(interaction_average - table_average)
        differences_from_linear.append(interaction_average - linear_average)
    differences_from_table = pd.DataFrame(differences_from_table)
    differences_from_linear = pd.DataFrame(differences_from_linear)

    result = pd.DataFrame()
    result['table'] = table_scores[score_names].mean()
    result['linear'] = linear_scores[score_names].mean()
    result['linear_interaction'] = interaction_scores[score_names].mean()
    result['minus_table'] = result['linear_interaction'] - result['table']
    result['minus_table_low'] = differences_from_table.quantile(0.025)
    result['minus_table_high'] = differences_from_table.quantile(0.975)
    result['minus_linear'] = result['linear_interaction'] - result['linear']
    result['minus_linear_low'] = differences_from_linear.quantile(0.025)
    result['minus_linear_high'] = differences_from_linear.quantile(0.975)
    result.index.name = 'metric'
    return result


# 6. compare in every test month, and on the headline months (September to December)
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
    print(result.drop(columns=['scope', 'trips', 'days']).round(2))

headline_part = predictions[predictions['fold'].isin(headline_months)]
headline_result = compare_models(headline_part)
headline_result['scope'] = 'headline Sep-Dec'
headline_result['trips'] = len(headline_part)
headline_result['days'] = headline_part['day'].nunique()
all_results.append(headline_result)

print()
print("HEADLINE, September to December | trips", len(headline_part), "| days", headline_part['day'].nunique())
print(headline_result.drop(columns=['scope', 'trips', 'days']).round(2))

# 7. save the predictions and the scores
scores = pd.concat(all_results).reset_index()

con.register('predictions_to_save', predictions)
con.sql("COPY predictions_to_save TO 'data/processed/model_linear_interaction_predictions_2025.parquet' (FORMAT PARQUET)")
con.register('scores_to_save', scores)
con.sql("COPY scores_to_save TO 'data/processed/model_linear_interaction_scores_2025.parquet' (FORMAT PARQUET)")

rows_predictions = con.sql("SELECT count(*) FROM read_parquet('data/processed/model_linear_interaction_predictions_2025.parquet')").fetchone()[0]
rows_scores = con.sql("SELECT count(*) FROM read_parquet('data/processed/model_linear_interaction_scores_2025.parquet')").fetchone()[0]
if rows_predictions != len(predictions) or rows_scores != len(scores):
    raise SystemExit("a saved file does not hold the rows of its table")
print()
print("saved: predictions", rows_predictions, "rows | scores", rows_scores, "rows")

# 8. record the interaction model as a run in MLflow (the table and the first linear model were recorded by src/model_linear.py)
mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')

for one_result in all_results:
    scope = one_result['scope'].iloc[0]

    with mlflow.start_run(run_name='linear_interaction | ' + scope):
        mlflow.log_param('model', 'linear_interaction')
        mlflow.log_param('description', 'linear quantile regression on the logarithm of the duration, with a separate hour pattern for weekends')
        mlflow.log_param('scope', scope)
        mlflow.log_param('inputs', 'pickup zone, pickup hour, day type, weekend x hour')
        mlflow.log_param('trips', int(one_result['trips'].iloc[0]))
        mlflow.log_param('days', int(one_result['days'].iloc[0]))

        for score_name in score_names:
            mlflow.log_metric(score_name, float(one_result.loc[score_name, 'linear_interaction']))
            for comparison in ['minus_table', 'minus_linear']:
                mlflow.log_metric(score_name + '_' + comparison, float(one_result.loc[score_name, comparison]))
                mlflow.log_metric(score_name + '_' + comparison + '_low', float(one_result.loc[score_name, comparison + '_low']))
                mlflow.log_metric(score_name + '_' + comparison + '_high', float(one_result.loc[score_name, comparison + '_high']))

print("MLflow: logged", len(all_results), "runs")