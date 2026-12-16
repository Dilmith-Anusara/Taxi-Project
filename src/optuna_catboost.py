"""Search the CatBoost settings with Optuna (stage 6), on April to August 2025 only.

The rules are in project-brief.md (2026-12-15):
- 100 tries; typical error and pinball are searched together;
- a try beats the tuned forest only if its pinball is lower by more than 0.01 and its typical error is not
  higher by more than 0.01, both over the whole 95% range; then the smallest model;
- none passing means the tuned forest stays.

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
from catboost import CatBoostRegressor, Pool

optuna.logging.set_verbosity(optuna.logging.WARNING)     # we print our own progress line

NUMBER_OF_TRIALS = 100
TEST_MONTHS = [4, 5, 6, 7, 8]
MARGIN = 0.01
STUDY_FILE = 'sqlite:///data/processed/optuna_catboost.db'

INPUT_COLUMNS = {'zone': ['zone', 'hour', 'is_weekend'],
                 'zone and usual time': ['zone', 'usual_minutes', 'hour', 'is_weekend']}

# the CatBoost of the first look: it goes in as the first try
CURRENT = {'inputs': 'zone', 'depth': 6, 'learning_rate': 0.1, 'iterations': 800,
           'l2_leaf_reg': 3.0, 'target': 'minutes'}

con = duckdb.connect()


# ---- 1. the trips of each test month, and the tuned forest's saved answers ----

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
  SELECT fold, day, zone, duration_minutes, forest_tuned_typical, forest_tuned_safe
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

folds = {}
for test_month in TEST_MONTHS:
    data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
    train = data[data['month'] < test_month]
    test = data[data['month'] == test_month].reset_index(drop=True)
    fold = saved[saved['fold'] == test_month].reset_index(drop=True)
    same_trips = (len(fold) == len(test)
                  and (fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                  and (fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
    if not same_trips:
        raise SystemExit(f"month {test_month}: not the same test trips as the tuned forest")
    folds[test_month] = (train, test, fold)


# ---- 2. score answers by day (SQL) ----

def score_by_day(answers):
    """answers: one row per test trip with day, duration_minutes, typical, safe"""
    con.register('scored_answers', answers)
    return con.sql("""
      SELECT strftime(day, '%Y-%m-%d') AS day,
             count(*) AS trips,
             sum(abs(duration_minutes - typical)) AS typical_error,
             sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                      ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
             sum(CASE WHEN duration_minutes <= safe THEN 100.0 ELSE 0.0 END) AS within_safe_pct,
             sum(safe) AS safe_minutes
      FROM scored_answers
      GROUP BY day
      ORDER BY day
    """).df()


reference = pd.concat([folds[m][2] for m in TEST_MONTHS], ignore_index=True)
reference_by_day = score_by_day(pd.DataFrame({'day': reference['day'],
                                              'duration_minutes': reference['duration_minutes'],
                                              'typical': reference['forest_tuned_typical'],
                                              'safe': reference['forest_tuned_safe']}))
reference_trips = reference_by_day['trips'].sum()
reference_scores = (reference_by_day['typical_error'].sum() / reference_trips,
                    reference_by_day['pinball'].sum() / reference_trips)


# ---- 3. try one set of settings: five fits, scores added up by day (Python) ----

def evaluate(settings):
    columns = INPUT_COLUMNS[settings['inputs']]
    parts = []
    for test_month in TEST_MONTHS:
        train, test, fold = folds[test_month]
        target = train['duration_minutes']
        if settings['target'] == 'logarithm':
            target = np.log(target)

        model = CatBoostRegressor(loss_function='MultiQuantile:alpha=0.5,0.9',
                                  iterations=settings['iterations'], learning_rate=settings['learning_rate'],
                                  depth=settings['depth'], l2_leaf_reg=settings['l2_leaf_reg'],
                                  random_seed=1, verbose=0, allow_writing_files=False)
        model.fit(Pool(train[columns], target, cat_features=['zone']))
        answers = model.predict(Pool(test[columns], cat_features=['zone']))
        if settings['target'] == 'logarithm':
            answers = np.exp(answers)                         # back to minutes

        parts.append(pd.DataFrame({'day': fold['day'], 'duration_minutes': fold['duration_minutes'],
                                   'typical': answers[:, 0],
                                   'safe': np.maximum(answers[:, 1], answers[:, 0])}))  # raised if below typical

        if test_month == TEST_MONTHS[-1]:
            model_mb = len(pickle.dumps(model)) / 1e6         # size of the August model

    return score_by_day(pd.concat(parts, ignore_index=True)), model_mb


def objective(trial):
    settings = {
        'inputs': trial.suggest_categorical('inputs', list(INPUT_COLUMNS)),
        'depth': trial.suggest_int('depth', 4, 8),
        'learning_rate': trial.suggest_float('learning_rate', 0.03, 0.3, log=True),
        'iterations': trial.suggest_int('iterations', 200, 1000, step=50),
        'l2_leaf_reg': trial.suggest_float('l2_leaf_reg', 1.0, 30.0, log=True),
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


# ---- 4. run the search (or carry on where it stopped) ----

study = optuna.create_study(study_name='catboost', storage=STUDY_FILE, load_if_exists=True,
                            directions=['minimize', 'minimize'])
finished = len([t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE])
# TPE learns from the finished tries where to look next; the seed changes when the search is resumed
study.sampler = optuna.samplers.TPESampler(seed=1 + finished, n_startup_trials=20)

if not any(t.state == optuna.trial.TrialState.COMPLETE and t.params == CURRENT for t in study.trials):
    study.enqueue_trial(CURRENT)          # also covers a stop during the very first try

print("finished tries:", finished, "| to run:", max(NUMBER_OF_TRIALS - finished, 0))
study.optimize(objective, n_trials=max(NUMBER_OF_TRIALS - finished, 0), catch=(MemoryError,))


# ---- 5. the pass test against the tuned forest, for every try ----

complete = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
starting = [t for t in complete if t.params == CURRENT][0]


def gap(candidate, name):
    """candidate minus the tuned forest for one score, with a 95% range from redrawing whole days"""
    new = candidate.user_attrs['by_day']
    if new['day'] != reference_by_day['day'].tolist():
        raise SystemExit("a try was scored on different days from the tuned forest")
    trips = reference_by_day['trips'].to_numpy()
    change = np.array(new[name]) - reference_by_day[name].to_numpy()
    # 1000 pretend samples of days, with repeats: the same picks for every try
    chosen = np.random.default_rng(1).integers(0, len(trips), size=(1000, len(trips)))
    redrawn = change[chosen].sum(axis=1) / trips[chosen].sum(axis=1)
    low, high = np.quantile(redrawn, [0.025, 0.975])
    return change.sum() / trips.sum(), low, high


rows = []
for trial in complete:
    typical_change, typical_low, typical_high = gap(trial, 'typical_error')
    pinball_change, pinball_low, pinball_high = gap(trial, 'pinball')
    rows.append({'try': trial.number + 1, **trial.params,
                 'typical_error': trial.values[0], 'pinball': trial.values[1],
                 'typical_change': typical_change, 'typical_low': typical_low, 'typical_high': typical_high,
                 'pinball_change': pinball_change, 'pinball_low': pinball_low, 'pinball_high': pinball_high,
                 'model_mb': trial.user_attrs['model_mb'],
                 'passes': bool(pinball_high < -MARGIN and typical_high <= MARGIN)})
checked = pd.DataFrame(rows)

print()
print(f"TUNED FOREST (to beat): typical {reference_scores[0]:.3f} | pinball {reference_scores[1]:.3f}")
print(f"STARTING CATBOOST (try {starting.number + 1}): typical {starting.values[0]:.3f} | pinball {starting.values[1]:.3f}")
print()
print("the 8 tries with the lowest pinball (change = minus the tuned forest, below zero = better)")
show = ['try', 'inputs', 'depth', 'learning_rate', 'iterations', 'l2_leaf_reg', 'target', 'typical_error', 'pinball',
        'typical_change', 'typical_high', 'pinball_change', 'pinball_high', 'model_mb', 'passes']
print(checked.sort_values('pinball').head(8)[show].round(3).to_string(index=False))

passing = checked[checked['passes']].sort_values('model_mb')
print()
print("TRIES THAT PASS:", len(passing), "of", len(checked))
if len(passing) > 0:
    print(passing.head(10)[show].round(3).to_string(index=False))
    print()
    print("RESULT: try", int(passing.iloc[0]['try']), "beats the tuned forest (smallest model of all that pass)")
else:
    print()
    print("RESULT: no try passes; the tuned forest stays")


# ---- 6. save, and record every try in MLflow (once) ----

checked.to_parquet('data/processed/optuna_catboost_tries_2025.parquet', index=False)

if finished < NUMBER_OF_TRIALS <= len(complete):          # the search finished in this run
    mlflow.set_tracking_uri('sqlite:///mlflow.db')
    mlflow.set_experiment('jfk-travel-time')
    for t in complete:
        with mlflow.start_run(run_name=f'catboost_optuna | try {t.number + 1}'):
            mlflow.log_param('model', 'catboost_optuna')
            mlflow.log_param('scope', 'April to August')
            for name, value in t.params.items():
                mlflow.log_param(name, value)
            mlflow.log_metric('typical_error', t.values[0])
            mlflow.log_metric('pinball', t.values[1])
            mlflow.log_metric('model_mb', t.user_attrs['model_mb'])
    print("MLflow: logged", len(complete), "tries")
print("saved: optuna_catboost_tries_2025.parquet")
