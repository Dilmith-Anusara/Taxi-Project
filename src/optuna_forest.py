"""Search the forest's settings with Optuna (stage 6), on April to August 2025 only.

The rules are in project-brief.md (2026-12-14):
- search all the settings, 100 tries, typical error and pinball at once;
- the shortlist is the tries that no other try beats on both scores;
- a try replaces the current forest only if its pinball is better by more than 0.01 and its
  typical error is not worse by more than 0.01, both by the whole 95% range; then the smallest model.
- this test was first applied to the shortlist only, and widened to all tries after seeing the results.

Every finished try is saved, so the search can be stopped (Ctrl+C) and started again.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import pickle
import time

import duckdb
import mlflow
import numpy as np
import optuna
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor

optuna.logging.set_verbosity(optuna.logging.WARNING)     # we print our own progress line

NUMBER_OF_TRIALS = 100
TEST_MONTHS = [4, 5, 6, 7, 8]
INPUTS = ['usual_minutes', 'hour', 'is_weekend']
NO_DEPTH_LIMIT = 21                    # the search uses depth 4 to 20; 21 stands for "no limit"
MARGIN = 0.01
STUDY_FILE = 'sqlite:///data/processed/optuna_forest.db'

# the forest we have now: it goes in as the first try
CURRENT = {'min_samples_leaf': 30, 'max_features': 3, 'depth': NO_DEPTH_LIMIT,
           'max_samples_leaf': 10, 'n_estimators': 100, 'target': 'minutes'}

con = duckdb.connect()


# ---- 1. the trips of each test month, with the zone's usual time ----

con.sql("""
  CREATE TABLE trips AS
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

FOLD_QUERY = """
  WITH zone_usual AS (
    SELECT zone, median(duration_minutes) AS usual_minutes
    FROM trips
    WHERE month >= 3 AND month < $test_month          -- training months only
    GROUP BY zone
  )
  SELECT t.month, t.day, t.hour, t.is_weekend, t.duration_minutes, u.usual_minutes
  FROM trips AS t
  JOIN zone_usual AS u ON u.zone = t.zone
  WHERE t.month >= 3 AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""

folds = {}
for test_month in TEST_MONTHS:
    data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
    folds[test_month] = (data[data['month'] < test_month], data[data['month'] == test_month])


# ---- 2. try one set of settings: five forests, scores added up by day ----

class ByteCounter:
    """counts the bytes of a saved model without keeping a second copy in memory"""
    def __init__(self):
        self.total = 0

    def write(self, data):
        self.total += memoryview(data).nbytes


def evaluate(settings):
    answers_by_month = []

    for test_month in TEST_MONTHS:
        train, test = folds[test_month]

        target = train['duration_minutes']
        if settings['target'] == 'logarithm':
            target = np.log(target)

        max_depth = settings['depth']
        if max_depth == NO_DEPTH_LIMIT:
            max_depth = None

        forest = RandomForestQuantileRegressor(n_estimators=settings['n_estimators'],
                                               min_samples_leaf=settings['min_samples_leaf'],
                                               max_features=settings['max_features'],
                                               max_depth=max_depth,
                                               max_samples_leaf=settings['max_samples_leaf'],
                                               random_state=1)
        forest.fit(train[INPUTS], target)
        answers = forest.predict(test[INPUTS], quantiles=[0.5, 0.9])
        if settings['target'] == 'logarithm':
            answers = np.exp(answers)                   # back to minutes

        part = test[['day', 'duration_minutes']].copy()
        part['typical'] = answers[:, 0]
        part['safe'] = answers[:, 1]
        answers_by_month.append(part)

        if test_month == TEST_MONTHS[-1]:               # size of the biggest forest (August)
            counter = ByteCounter()
            pickle.dump(forest, counter)
            model_mb = counter.total / 1e6

    con.register('answers', pd.concat(answers_by_month, ignore_index=True))
    by_day = con.sql("""
      SELECT strftime(day, '%Y-%m-%d') AS day,
             count(*) AS trips,
             sum(abs(duration_minutes - typical)) AS typical_error,
             sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                      ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
             sum(CASE WHEN duration_minutes <= safe THEN 100.0 ELSE 0.0 END) AS within_safe_pct,
             sum(safe) AS safe_minutes
      FROM answers
      GROUP BY day
      ORDER BY day
    """).df()
    return by_day, model_mb


def objective(trial):
    settings = {
        'min_samples_leaf': trial.suggest_int('min_samples_leaf', 5, 200, log=True),
        'max_features': trial.suggest_int('max_features', 1, 3),
        'depth': trial.suggest_int('depth', 4, NO_DEPTH_LIMIT),
        'max_samples_leaf': trial.suggest_int('max_samples_leaf', 5, 300, log=True),
        'n_estimators': trial.suggest_int('n_estimators', 50, 300, step=10),
        'target': trial.suggest_categorical('target', ['minutes', 'logarithm']),
    }
    start_time = time.time()
    by_day, model_mb = evaluate(settings)

    trips = by_day['trips'].sum()
    typical_error = float(by_day['typical_error'].sum() / trips)
    pinball = float(by_day['pinball'].sum() / trips)

    # kept with the try, so the ranges can be worked out later without fitting again
    trial.set_user_attr('by_day', by_day.to_dict('list'))
    trial.set_user_attr('model_mb', model_mb)

    print(f"try {trial.number + 1:3} | typical {typical_error:.3f} | pinball {pinball:.3f} "
          f"| {model_mb:6.1f} MB | {time.time() - start_time:4.0f} s | {settings}", flush=True)
    return typical_error, pinball


# ---- 3. run the search (or carry on where it stopped) ----

study = optuna.create_study(study_name='forest', storage=STUDY_FILE, load_if_exists=True,
                            directions=['minimize', 'minimize'])
finished = len([t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE])
# TPE learns from the finished tries where to look next; the seed changes when the search is resumed
study.sampler = optuna.samplers.TPESampler(seed=1 + finished, n_startup_trials=20)

if not any(t.state == optuna.trial.TrialState.COMPLETE and t.params == CURRENT for t in study.trials):
    study.enqueue_trial(CURRENT)          # also covers a stop during the very first try

print("finished tries:", finished, "| to run:", max(NUMBER_OF_TRIALS - finished, 0))
study.optimize(objective, n_trials=max(NUMBER_OF_TRIALS - finished, 0), catch=(MemoryError,))


# ---- 4. the shortlist, and rule 4 against the current forest ----

complete = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
current = [t for t in complete if t.params == CURRENT][0]


def gap(candidate, name):
    """candidate minus current for one score, with a 95% range from redrawing whole days"""
    new = candidate.user_attrs['by_day']
    old = current.user_attrs['by_day']
    if new['day'] != old['day']:
        raise SystemExit("two tries were scored on different days")

    trips = np.array(old['trips'])
    change = np.array(new[name]) - np.array(old[name])
    # 1000 pretend samples of days, with repeats: the same picks for every candidate
    chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))
    redrawn = change[chosen].sum(axis=1) / trips[chosen].sum(axis=1)
    low, high = np.quantile(redrawn, [0.025, 0.975])
    return change.sum() / trips.sum(), low, high


shortlist_numbers = [t.number for t in study.best_trials]
rows = []
for trial in complete:
    typical_change, typical_low, typical_high = gap(trial, 'typical_error')
    pinball_change, pinball_low, pinball_high = gap(trial, 'pinball')
    rows.append({'try': trial.number + 1, **trial.params,
                 'typical_error': trial.values[0], 'pinball': trial.values[1],
                 'typical_change': typical_change, 'typical_low': typical_low, 'typical_high': typical_high,
                 'pinball_change': pinball_change, 'pinball_low': pinball_low, 'pinball_high': pinball_high,
                 'model_mb': trial.user_attrs['model_mb'],
                 'passes': bool(pinball_high < -MARGIN and typical_high <= MARGIN),
                 'on_shortlist': trial.number in shortlist_numbers})
checked = pd.DataFrame(rows)
shortlist = checked[checked['on_shortlist']].sort_values('pinball')

print()
print(f"CURRENT forest (try {current.number + 1}): typical {current.values[0]:.3f} "
      f"| pinball {current.values[1]:.3f} | {current.user_attrs['model_mb']:.1f} MB")
print()
print("SHORTLIST: not beaten on both scores (depth 21 = no limit; change = minus current, below zero = better)")
print(shortlist.round(3).to_string(index=False))

# the rule as first written looked at the shortlist only; it was widened to all tries
# after seeing the results (project-brief.md, 2026-12-14). Both answers are printed.
passing_shortlist = shortlist[shortlist['passes']].sort_values('model_mb')
passing_all = checked[checked['passes']].sort_values('model_mb')

print()
print("ALL TRIES THAT PASS:", len(passing_all), "of", len(checked), "| the 10 smallest:")
print(passing_all.head(10).round(3).to_string(index=False))

print()
if len(passing_shortlist) > 0:
    print("first rule (shortlist only): try", int(passing_shortlist.iloc[0]['try']))
if len(passing_all) == 0:
    print("RESULT: no try passes rule 4; the current forest stays")
else:
    print("RESULT: try", int(passing_all.iloc[0]['try']), "replaces the current forest (smallest model of all that pass)")


# ---- 5. save, and record every try in MLflow (once) ----

all_tries = pd.DataFrame([{'try': t.number + 1, **t.params, 'typical_error': t.values[0],
                           'pinball': t.values[1], 'model_mb': t.user_attrs['model_mb']} for t in complete])
all_tries.to_parquet('data/processed/optuna_forest_tries_2025.parquet', index=False)
checked.to_parquet('data/processed/optuna_forest_gaps_2025.parquet', index=False)

if finished < NUMBER_OF_TRIALS <= len(complete):          # the search finished in this run
    mlflow.set_tracking_uri('sqlite:///mlflow.db')
    mlflow.set_experiment('jfk-travel-time')
    for t in complete:
        with mlflow.start_run(run_name=f'forest_optuna | try {t.number + 1}'):
            mlflow.log_param('model', 'forest_optuna')
            mlflow.log_param('scope', 'April to August')
            for name, value in t.params.items():
                mlflow.log_param(name, value)
            mlflow.log_metric('typical_error', t.values[0])
            mlflow.log_metric('pinball', t.values[1])
            mlflow.log_metric('model_mb', t.user_attrs['model_mb'])
    print("MLflow: logged", len(complete), "tries")
print("saved: optuna_forest_tries_2025.parquet and optuna_forest_gaps_2025.parquet")
