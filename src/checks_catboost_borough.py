"""Does adding the borough as an input help CatBoost where try 4 is weak? One fit, not a search (stage 6).

project-brief.md, 2026-12-16. Try 4's exact settings, plus the borough as a category input, fitted for
every test month of April to August and September to December.

Bar, set before running. It passes only if, in BOTH periods:
  (1) Brooklyn's share within the safe time is higher than try 4's, over the whole 95% range;
  (2) overall typical error and pinball are not higher than try 4's by more than 0.01, over the whole range.
Rare zones are reported but are not part of the bar.
Brooklyn's average safe time is printed too: a higher share within the safe time can come from longer
safe times.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import duckdb
import mlflow
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)

PERIODS = {'Apr-Aug': [4, 5, 6, 7, 8], 'Sep-Dec': [9, 10, 11, 12]}
INPUTS = ['zone', 'borough', 'usual_minutes', 'hour', 'is_weekend']
TRY_4 = {'depth': 4, 'learning_rate': 0.04733939941273726, 'iterations': 850, 'l2_leaf_reg': 26.93021084326522}
MARGIN = 0.01
RARE_BELOW = 30              # training trips
SMALLEST_GROUP = 100         # a group with fewer test trips than this in a period is left out
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'below_typical_pct', 'safe_minutes']
SAME_AS_SEARCH = 1e-4

con = duckdb.connect()


# ---- 1. read the trips, and try 4's saved answers ----

con.sql("""
  CREATE TABLE trips AS
  SELECT month(t.tpep_pickup_datetime) AS month,
         hour(t.tpep_pickup_datetime) AS hour,
         CASE WHEN t.day_type = 'weekend' THEN 1 ELSE 0 END AS is_weekend,
         t.PULocationID AS zone,
         z.Borough AS borough,
         t.duration_minutes,
         t.tpep_pickup_datetime AS pickup
  FROM read_parquet('data/processed/trips_2025.parquet') AS t
  LEFT JOIN read_parquet('data/processed/zones.parquet') AS z ON z.LocationID = t.PULocationID
  WHERE t.day_type IN ('weekday', 'weekend')
""")

saved = pd.concat([
    pd.read_parquet('data/processed/catboost_try4_apr_aug_predictions_2025.parquet'),
    pd.read_parquet('data/processed/catboost_winner_predictions_2025.parquet'),
], ignore_index=True)[['fold', 'day', 'zone', 'duration_minutes', 'try_4_typical', 'try_4_safe']]

FOLD_QUERY = """
  WITH zone_usual AS (
    SELECT zone, median(duration_minutes) AS usual_minutes, count(*) AS train_trips
    FROM trips
    WHERE month >= 3 AND month < $test_month          -- training months only
    GROUP BY zone
  )
  SELECT t.month, t.hour, t.is_weekend, t.zone, t.borough, t.duration_minutes,
         u.usual_minutes, u.train_trips
  FROM trips AS t
  JOIN zone_usual AS u ON u.zone = t.zone
  WHERE t.month >= 3 AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""


# ---- 2. fit try 4's settings with the borough added, one test month at a time ----

parts = []
for period, months in PERIODS.items():
    for test_month in months:
        data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
        train = data[data['month'] < test_month]
        test = data[data['month'] == test_month].reset_index(drop=True)

        fold = saved[saved['fold'] == test_month].reset_index(drop=True)
        same_trips = (len(fold) == len(test)
                      and (fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                      and (fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
        if not same_trips:
            raise SystemExit(f"month {test_month}: not the same test trips as try 4's saved answers")

        model = CatBoostRegressor(loss_function='MultiQuantile:alpha=0.5,0.9',
                                  iterations=TRY_4['iterations'], learning_rate=TRY_4['learning_rate'],
                                  depth=TRY_4['depth'], l2_leaf_reg=TRY_4['l2_leaf_reg'],
                                  random_seed=1, verbose=0, allow_writing_files=False)
        model.fit(Pool(train[INPUTS], np.log(train['duration_minutes']), cat_features=['zone', 'borough']))
        answers = np.exp(model.predict(Pool(test[INPUTS], cat_features=['zone', 'borough'])))   # back to minutes

        fold['period'] = period
        fold['borough'] = test['borough']
        fold['train_trips'] = test['train_trips']
        fold['borough_typical'] = answers[:, 0]
        fold['borough_safe'] = np.maximum(answers[:, 1], answers[:, 0])    # a safe time below the typical time is raised to it
        parts.append(fold)
        print("fitted test month", test_month, flush=True)

predictions = pd.concat(parts, ignore_index=True)


# ---- 3. score both models by group and day (SQL) ----

long_parts = []
for model, prefix in [('try_4', 'try_4'), ('try_4_borough', 'borough')]:
    part = predictions[['period', 'day', 'borough', 'train_trips', 'duration_minutes']].copy()
    part['model'] = model
    part['typical'] = predictions[prefix + '_typical']
    part['safe'] = predictions[prefix + '_safe']
    long_parts.append(part)
con.register('answers', pd.concat(long_parts, ignore_index=True))


def add_up(group_name):
    """one row per period, group, model and day; group_name is an SQL expression for the group"""
    return con.sql(f"""
      SELECT period, {group_name} AS group_name, model, day,
             count(*) AS trips,
             sum(abs(duration_minutes - typical)) AS typical_error,
             sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                      ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
             sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
             sum(CASE WHEN duration_minutes <= typical THEN 100 ELSE 0 END) AS below_typical_pct,
             sum(safe) AS safe_minutes
      FROM answers
      GROUP BY ALL
      ORDER BY period, group_name, model, day
    """).df()


by_day = pd.concat([
    add_up("'all trips'"),
    add_up("'borough: ' || CASE WHEN borough IN ('Brooklyn', 'Manhattan', 'Queens') THEN borough ELSE 'other' END"),
    add_up("CASE WHEN train_trips < " + str(RARE_BELOW) + " THEN 'rare zones' ELSE 'other zones' END"),
], ignore_index=True)


# ---- 4. each group's scores, and the borough version minus try 4, with 95% ranges (Python) ----

rows = []
for (period, group), part in by_day.groupby(['period', 'group_name']):
    old = part[part['model'] == 'try_4'].reset_index(drop=True)
    new = part[part['model'] == 'try_4_borough'].reset_index(drop=True)
    if old['day'].tolist() != new['day'].tolist():
        raise SystemExit(f"{period} {group}: the two models were scored on different days")
    trips_per_day = old['trips'].to_numpy()
    if trips_per_day.sum() < SMALLEST_GROUP:
        continue
    chosen = np.random.default_rng(1).integers(0, len(trips_per_day), size=(1000, len(trips_per_day)))
    redrawn_trips = trips_per_day[chosen].sum(axis=1)
    for score in SCORES:
        change = new[score].to_numpy() - old[score].to_numpy()
        low, high = np.quantile(change[chosen].sum(axis=1) / redrawn_trips, [0.025, 0.975])
        rows.append({'period': period, 'group': group, 'score': score,
                     'trips': int(trips_per_day.sum()), 'days': len(trips_per_day),
                     'try_4': old[score].sum() / trips_per_day.sum(),
                     'with_borough': new[score].sum() / trips_per_day.sum(),
                     'gap': change.sum() / trips_per_day.sum(), 'low': low, 'high': high})
result = pd.DataFrame(rows)

print()
print("with borough minus try 4 (below zero = the borough version is lower)")
for score in SCORES:
    print()
    print(score)
    print(result[result['score'] == score][['period', 'group', 'trips', 'days', 'try_4', 'with_borough',
                                            'gap', 'low', 'high']].round(3).to_string(index=False))


# ---- 5. checks, then the bar ----

# try 4's own overall scores must match the ones reported before
tries = pd.read_parquet('data/processed/optuna_catboost_tries_2025.parquet')
winner_scores = pd.read_parquet('data/processed/catboost_winner_scores_2025.parquet')
earlier = {('Apr-Aug', 'typical_error'): tries[tries['try'] == 4]['typical_error'].iloc[0],
           ('Apr-Aug', 'pinball'): tries[tries['try'] == 4]['pinball'].iloc[0]}
for score in ['typical_error', 'pinball']:
    earlier[('Sep-Dec', score)] = winner_scores[(winner_scores['model'] == 'try_4')
                                                & (winner_scores['metric'] == score)]['value'].iloc[0]
print()
for (period, score), value in earlier.items():
    now = result[(result['period'] == period) & (result['group'] == 'all trips') & (result['score'] == score)]['try_4'].iloc[0]
    print("CHECK: try 4,", period, score, "|", round(now, 6), "now |", round(value, 6), "before |",
          "same" if abs(now - value) < SAME_AS_SEARCH else "DIFFERENT")


def pick(period, group, score):
    return result[(result['period'] == period) & (result['group'] == group)
                  & (result['score'] == score)].iloc[0]


print()
print("THE BAR (in both periods)")
passed = True
for period in PERIODS:
    brooklyn = pick(period, 'borough: Brooklyn', 'within_safe_pct')
    ok = brooklyn['low'] > 0
    passed = passed and ok
    print(f"  {period} (1) Brooklyn within safe: {brooklyn['gap']:+.2f} points ({brooklyn['low']:+.2f} to {brooklyn['high']:+.2f}),"
          f" need the whole range above 0 | {'ok' if ok else 'NOT MET'}")
    for score in ['typical_error', 'pinball']:
        overall = pick(period, 'all trips', score)
        ok = overall['high'] <= MARGIN
        passed = passed and ok
        print(f"  {period} (2) overall {score}: {overall['gap']:+.3f} ({overall['low']:+.3f} to {overall['high']:+.3f}),"
              f" need the upper end at most {MARGIN} | {'ok' if ok else 'NOT MET'}")
    safe_minutes = pick(period, 'borough: Brooklyn', 'safe_minutes')
    print(f"  {period} for information: Brooklyn average safe time {safe_minutes['try_4']:.2f} -> {safe_minutes['with_borough']:.2f} minutes")

print()
print("RESULT:", "the borough version meets the bar" if passed else "the borough version does not meet the bar; try 4 stays")


# ---- 6. save and record ----

predictions.to_parquet('data/processed/catboost_borough_predictions_2025.parquet', index=False)
result.to_parquet('data/processed/catboost_borough_check_2025.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
for period in PERIODS:
    with mlflow.start_run(run_name=f'catboost_try_4_borough | {period}'):
        mlflow.log_param('model', 'catboost_try_4_borough')
        mlflow.log_param('scope', period)
        mlflow.log_param('inputs', 'zone, borough and usual time')
        mlflow.log_param('target', 'logarithm')
        for setting, value in TRY_4.items():
            mlflow.log_param(setting, value)
        for score in SCORES:
            mlflow.log_metric(score, float(pick(period, 'all trips', score)['with_borough']))
print()
print("saved: catboost_borough_predictions and catboost_borough_check | MLflow: logged", len(PERIODS), "runs")
