"""Does "days from the nearest holiday" help the forest? June to December 2025 (project-brief.md, 2026-12-14).

The input: -3 to -1 days before a holiday, +1 to +3 after, otherwise 10 ("far").
Trips on the holidays themselves are left out, as everywhere.

It is kept only if the forest with it is
- better than the current forest by more than 0.01 on typical error AND pinball on near-holiday trips, and
- not worse by more than 0.01 on either score over all trips,
both by the whole 95% range.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import duckdb
import mlflow
import numpy as np
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor

TEST_MONTHS = [6, 7, 8, 9, 10, 11, 12]
FAR = 10                                                       # the value for "no holiday within 3 days"
INPUTS = ['usual_minutes', 'hour', 'is_weekend', 'days_from_holiday']      # the only change: the last one
SETTINGS = {'n_estimators': 100, 'min_samples_leaf': 30, 'max_samples_leaf': 10, 'random_state': 1}
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
MARGIN = 0.01

con = duckdb.connect()


# ---- 1. read the trips and give each one its days from the nearest holiday ----

con.sql("""
  CREATE TABLE holidays AS
  SELECT CAST(date AS DATE) AS holiday
  FROM read_parquet('data/processed/dates_2025.parquet')
  WHERE holiday_name IS NOT NULL AND holiday_name <> ''
  UNION ALL
  SELECT DATE '2026-01-01'        -- known in advance; the last days of December are "before New Year"
""")

con.sql("""
  CREATE TABLE raw_trips AS
  SELECT month(tpep_pickup_datetime) AS month,
         CAST(tpep_pickup_datetime AS DATE) AS day,
         hour(tpep_pickup_datetime) AS hour,
         CASE WHEN day_type = 'weekend' THEN 1 ELSE 0 END AS is_weekend,
         PULocationID AS zone,
         duration_minutes,
         tpep_pickup_datetime AS pickup
  FROM read_parquet('data/processed/trips_2025.parquet')
  WHERE day_type IN ('weekday', 'weekend')
""")

# one row per date: the signed gap to the closest holiday within 3 days (negative = before it)
con.sql(f"""
  CREATE TABLE day_values AS
  SELECT d.day,
         coalesce(arg_min(date_diff('day', h.holiday, d.day),
                          abs(date_diff('day', h.holiday, d.day))), {FAR}) AS days_from_holiday
  FROM (SELECT DISTINCT day FROM raw_trips) AS d
  LEFT JOIN holidays AS h ON abs(date_diff('day', h.holiday, d.day)) <= 3
  GROUP BY d.day
""")

con.sql("""
  CREATE TABLE trips AS
  SELECT t.*, v.days_from_holiday
  FROM raw_trips AS t
  JOIN day_values AS v ON v.day = t.day
""")

# the current forest's saved answers
saved = con.sql("""
  SELECT fold, day, zone, duration_minutes, forest_typical, forest_safe
  FROM read_parquet('data/processed/model_forest_predictions_2025.parquet')
""").df()


# ---- 2. fit the forest with the new input, one test month at a time ----

FOLD_QUERY = """
  WITH zone_usual AS (
    SELECT zone, median(duration_minutes) AS usual_minutes
    FROM trips
    WHERE month >= 3 AND month < $test_month          -- training months only
    GROUP BY zone
  )
  SELECT t.month, t.hour, t.is_weekend, t.zone, t.duration_minutes, t.days_from_holiday, u.usual_minutes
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

    current['new_typical'] = answers[:, 0]
    current['new_safe'] = answers[:, 1]
    current['days_from_holiday'] = test['days_from_holiday'].to_numpy()
    parts.append(current)
    print("fitted test month", test_month, flush=True)

predictions = pd.concat(parts, ignore_index=True)


# ---- 3. score both forests by day (SQL) ----

con.register('predictions', predictions)
by_day = con.sql(f"""
  WITH answers AS (
    SELECT 'current' AS model, fold, day, days_from_holiday, duration_minutes,
           forest_typical AS typical, forest_safe AS safe
    FROM predictions
    UNION ALL
    SELECT 'with_holiday', fold, day, days_from_holiday, duration_minutes, new_typical, new_safe
    FROM predictions
  )
  SELECT model, fold, day, days_from_holiday,
         count(*) AS trips,
         sum(abs(duration_minutes - typical)) AS typical_error,
         sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                  ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
         sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
         sum(safe) AS safe_minutes
  FROM answers
  GROUP BY model, fold, day, days_from_holiday
  ORDER BY model, day
""").df()

near_holiday = by_day['days_from_holiday'] != FAR


# ---- 4. compare with 95% ranges, and apply the rule (Python) ----

def compare(part, scope):
    """with the holiday input minus without, on the days in `part`"""
    current = part[part['model'] == 'current'].reset_index(drop=True)
    new = part[part['model'] == 'with_holiday'].reset_index(drop=True)

    trips = current['trips'].to_numpy()
    # 1000 pretend samples: pick the days at random, with repeats. The same picks for both forests.
    chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))

    rows = []
    for score in SCORES:
        old_totals = current[score].to_numpy()
        new_totals = new[score].to_numpy()
        differences = (new_totals - old_totals)[chosen].sum(axis=1) / trips[chosen].sum(axis=1)
        low, high = np.quantile(differences, [0.025, 0.975])
        rows.append({'scope': scope, 'metric': score,
                     'current': old_totals.sum() / trips.sum(),
                     'with_holiday': new_totals.sum() / trips.sum(),
                     'difference': (new_totals - old_totals).sum() / trips.sum(),
                     'low': low, 'high': high,
                     'trips': int(trips.sum()), 'days': len(trips)})
    return pd.DataFrame(rows)


def show(result):
    print()
    print(result['scope'].iloc[0], "| trips", result['trips'].iloc[0], "| days", result['days'].iloc[0])
    print(result[['metric', 'current', 'with_holiday', 'difference', 'low', 'high']].round(3).to_string(index=False))


near_result = compare(by_day[near_holiday], 'NEAR A HOLIDAY, June to December')
all_result = compare(by_day, 'ALL TRIPS, June to December')
results = [near_result, all_result]

for test_month in TEST_MONTHS:
    results.append(compare(by_day[near_holiday & (by_day['fold'] == test_month)],
                           f'near a holiday, test month {test_month}'))
for value in [-3, -2, -1, 1, 2, 3]:
    results.append(compare(by_day[by_day['days_from_holiday'] == value],
                           f'near a holiday, day {value:+d}'))

for result in results:
    show(result)

deciding = ['typical_error', 'pinball']
better_near = bool((near_result.set_index('metric').loc[deciding, 'high'] < -MARGIN).all())
not_worse_overall = bool((all_result.set_index('metric').loc[deciding, 'high'] <= MARGIN).all())
passes = better_near and not_worse_overall

print()
print("better near holidays:", better_near, "| not worse over all trips:", not_worse_overall)
print("RESULT: the holiday input", "is kept" if passes else "is not kept")


# ---- 5. save and record ----

pd.concat(results).to_parquet('data/processed/holiday_input_comparison_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
for scope, result in [('near holidays, June to December', near_result),
                      ('all trips, June to December', all_result)]:
    table = result.set_index('metric')
    with mlflow.start_run(run_name='forest_holiday | ' + scope):
        mlflow.log_param('model', 'forest_holiday')
        mlflow.log_param('inputs', 'zone usual time, pickup hour, weekend, days from nearest holiday')
        mlflow.log_param('scope', scope)
        mlflow.log_param('trips', int(table['trips'].iloc[0]))
        mlflow.log_param('days', int(table['days'].iloc[0]))
        mlflow.log_param('kept', passes)
        for setting, value in SETTINGS.items():
            mlflow.log_param(setting, value)
        for score in SCORES:
            mlflow.log_metric(score, float(table.loc[score, 'with_holiday']))
            mlflow.log_metric(score + '_minus_forest', float(table.loc[score, 'difference']))
            mlflow.log_metric(score + '_minus_forest_low', float(table.loc[score, 'low']))
            mlflow.log_metric(score + '_minus_forest_high', float(table.loc[score, 'high']))
print("saved: holiday_input_comparison_2025.parquet | MLflow: logged 2 runs")
