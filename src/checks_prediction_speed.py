"""How long does a forest take to answer ONE trip? (A rider asks for one trip at a time.)

Both forests are fitted on March to November 2025, the largest training set of the folds, and asked
for the typical and safe time of 500 real December trips, one call each. A whole-month batch is timed
beside it for contrast. Also measured: the saved model's size and the time to load it.

Times depend on this computer and on what else it is doing. A server will differ.
"""
import pickle
import time

import duckdb
import numpy as np
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor

TEST_MONTH = 12
CALLS = 500
INPUTS = ['usual_minutes', 'hour', 'is_weekend']
FORESTS = {
    'forest': {'log_target': False,
               'settings': {'n_estimators': 100, 'min_samples_leaf': 30, 'max_samples_leaf': 10,
                            'random_state': 1}},
    'forest_tuned': {'log_target': True,
                     'settings': {'n_estimators': 130, 'min_samples_leaf': 33, 'max_features': 2,
                                  'max_depth': 12, 'max_samples_leaf': 8, 'random_state': 1}},
}

con = duckdb.connect()


# ---- 1. the training trips and the December trips, with the zone's usual time ----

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

data = con.execute("""
  WITH zone_usual AS (
    SELECT zone, median(duration_minutes) AS usual_minutes
    FROM trips
    WHERE month >= 3 AND month < $test_month
    GROUP BY zone
  )
  SELECT t.month, t.hour, t.is_weekend, t.duration_minutes, u.usual_minutes
  FROM trips AS t
  JOIN zone_usual AS u ON u.zone = t.zone
  WHERE t.month >= 3 AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
""", {'test_month': TEST_MONTH}).df()

train = data[data['month'] < TEST_MONTH]
test = data[data['month'] == TEST_MONTH]
some_trips = test.sample(CALLS, random_state=1)
print("training trips", len(train), "| single-trip calls", CALLS, "| batch size", len(test))


# ---- 2. fit each forest, then time it ----

def answer(forest, rows, log_target):
    """the typical and safe time for these trips, in minutes"""
    answers = forest.predict(rows[INPUTS], quantiles=[0.5, 0.9])
    if log_target:
        answers = np.exp(answers)
    return answers


results = []
for name, choice in FORESTS.items():
    target = train['duration_minutes']
    if choice['log_target']:
        target = np.log(target)
    forest = RandomForestQuantileRegressor(**choice['settings'])
    forest.fit(train[INPUTS], target)

    saved_model = pickle.dumps(forest)                  # in memory; nothing is written to disk
    start = time.perf_counter()
    forest = pickle.loads(saved_model)
    load_seconds = time.perf_counter() - start

    for row in range(5):                                # the first calls are slower; leave them out
        answer(forest, some_trips.iloc[[row]], choice['log_target'])

    milliseconds = []
    for row in range(CALLS):
        one_trip = some_trips.iloc[[row]]
        start = time.perf_counter()
        answer(forest, one_trip, choice['log_target'])
        milliseconds.append((time.perf_counter() - start) * 1000)
    milliseconds = np.array(milliseconds)

    start = time.perf_counter()
    answer(forest, test, choice['log_target'])
    batch_seconds = time.perf_counter() - start

    # 95% range of the middle time: redraw the calls, with repeats
    redrawn = np.random.default_rng(1).choice(milliseconds, size=(1000, CALLS), replace=True)
    low, high = np.quantile(np.median(redrawn, axis=1), [0.025, 0.975])

    results.append({'model': name, 'calls': CALLS,
                    'one_trip_ms_median': np.median(milliseconds), 'median_low': low, 'median_high': high,
                    'one_trip_ms_95th': np.quantile(milliseconds, 0.95),
                    'batch_ms_per_trip': batch_seconds * 1000 / len(test),
                    'load_seconds': load_seconds, 'model_mb': len(saved_model) / 1e6})

results = pd.DataFrame(results)
print()
print(results.set_index('model').T.round(3).to_string())
results.to_parquet('data/processed/forest_prediction_speed.parquet', index=False)
print()
print("saved: forest_prediction_speed.parquet")
