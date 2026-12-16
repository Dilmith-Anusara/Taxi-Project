"""The final test on 2026 (stage 6). Run it once, from the repo root, after: python src/clean.py 2026

Decisions in project-brief.md (2026-12-16). Five models, scored on the same non-holiday 2026 trips:
  table          the baseline table, built from 2025 (January-February table for January-February, March-December
                 table for the other months)
  forest_tuned   the tuned forest, trained on March to December 2025
  cat_1          CatBoost try 4 with the borough, as validated: trained on March to December 2025, no month
  cat_2          the same, trained on all of 2025, no month
  cat_3          the same as cat_2 with the month as a category input
cat_1 is the model in use. cat_2 and cat_3 are reported, not used to switch models. No search, no new
settings, and no rule or setting is changed after seeing these results (D3).

Headline: March to September 2026. January and February 2026 are reported on their own, flagged: the
March-December models have not seen those months. Test trips from a zone with no training trip are left out
and counted. Every figure comes with its trips and days and a 95% range from redrawing whole days.
"""
import os
os.environ['MLFLOW_DISABLE_TELEMETRY'] = 'true'

import duckdb
import mlflow
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool
from quantile_forest import RandomForestQuantileRegressor

import baseline

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
pd.set_option('display.max_rows', 200)

TRAIN_FILE = 'data/processed/trips_2025.parquet'
TEST_FILE = 'data/processed/trips_2026.parquet'
MAR_DEC_MONTHS = list(range(3, 13))        # training months of the validated models
ALL_MONTHS = list(range(1, 13))            # training months of cat_2 and cat_3
TEST_MONTHS = list(range(1, 10))
HEADLINE_MONTHS = [3, 4, 5, 6, 7, 8, 9]
JAN_FEB_MONTHS = [1, 2]
TABLE_MONTHS = {'Jan-Feb': [1, 2], 'Mar-Dec': MAR_DEC_MONTHS}      # months each table is built from

# settings found before, from the searches on 2025 (not changed)
FOREST = {'n_estimators': 130, 'min_samples_leaf': 33, 'max_features': 2, 'max_depth': 12,
          'max_samples_leaf': 8, 'random_state': 1}
FOREST_INPUTS = ['usual_minutes', 'hour', 'is_weekend']
TRY_4 = {'depth': 4, 'learning_rate': 0.04733939941273726, 'iterations': 850, 'l2_leaf_reg': 26.93021084326522}
CAT_INPUTS = ['zone', 'borough', 'usual_minutes', 'hour', 'is_weekend']

MODELS = ['table', 'forest_tuned', 'cat_1', 'cat_2', 'cat_3']
COMPARISONS = [('cat_1', 'table'), ('cat_1', 'forest_tuned'), ('cat_2', 'cat_1'), ('cat_3', 'cat_2'),
               ('forest_tuned', 'table')]                  # each pair is "first minus second"
SCORES = {'typical_error': 'error', 'pinball': 'pinball', 'within_safe_pct': 'within', 'safe_minutes': 'safe'}
SMALLEST_GROUP = 100

con = duckdb.connect()


# ---- 1. read the trips (SQL): 2025 for training, 2026 for the test ----

def read_trips(path):
    return con.sql(f"""
      SELECT month(t.tpep_pickup_datetime) AS month,
             CAST(t.tpep_pickup_datetime AS DATE) AS day,
             hour(t.tpep_pickup_datetime) AS hour,
             CASE WHEN t.day_type = 'weekend' THEN 1 ELSE 0 END AS is_weekend,
             t.day_type,
             t.PULocationID AS zone,
             z.Borough AS borough,
             t.high_fare,
             t.duration_minutes
      FROM read_parquet('{path}') AS t
      JOIN read_parquet('data/processed/zones.parquet') AS z ON z.LocationID = t.PULocationID
      WHERE t.day_type IN ('weekday', 'weekend')
      ORDER BY t.tpep_pickup_datetime, t.PULocationID, t.duration_minutes
    """).df()


def zone_usual_time(train):
    """the median duration of each zone's training trips"""
    con.register('training_trips', train)
    return con.sql("""
      SELECT zone, median(duration_minutes) AS usual_minutes
      FROM training_trips
      GROUP BY zone
    """).df().set_index('zone')['usual_minutes']


zones = con.sql("""
  SELECT LocationID AS zone, Zone AS zone_name, Borough AS borough
  FROM read_parquet('data/processed/zones.parquet')
  WHERE LocationID NOT IN (264, 265)
""").df()

history = read_trips(TRAIN_FILE)
history['block'] = [baseline.block_label(d, h) for d, h in zip(history['day_type'], history['hour'])]
train_mar_dec = history[history['month'].isin(MAR_DEC_MONTHS)].copy()
train_all = history[history['month'].isin(ALL_MONTHS)].copy()

test = read_trips(TEST_FILE)
test = test[test['month'].isin(TEST_MONTHS)]

usual_mar_dec = zone_usual_time(train_mar_dec)
usual_all = zone_usual_time(train_all)
if not set(usual_mar_dec.index) <= set(usual_all.index):
    raise SystemExit("a zone of the March-December training set is missing from the all-2025 set")

known = test['zone'].isin(usual_mar_dec.index)
print("training trips: March to December", len(train_mar_dec), "| all of 2025", len(train_all))
print("test trips (2026, weekday and weekend):", len(test),
      "| left out, zone with no training trip:", int((~known).sum()),
      "from", test.loc[~known, 'zone'].nunique(), "zones")
test = test[known].reset_index(drop=True)
test['usual_mar_dec'] = test['zone'].map(usual_mar_dec)
test['usual_all'] = test['zone'].map(usual_all)
train_mar_dec['usual_minutes'] = train_mar_dec['zone'].map(usual_mar_dec)
train_all['usual_minutes'] = train_all['zone'].map(usual_all)
print("test trips used:", len(test), "| months", sorted(test['month'].unique()))


# ---- 2. the table baseline, built from 2025 for each period ----

test['period'] = np.where(test['month'] <= 2, 'Jan-Feb', 'Mar-Dec')
tables = []
for period in sorted(test['period'].unique()):
    training = history[history['month'].isin(TABLE_MONTHS[period])]
    table = baseline.build_table(training, zones, period, with_ranges=False)
    tables.append(table[['period', 'zone', 'day_type', 'hour', 'typical_minutes', 'safe_minutes']])
test = test.merge(pd.concat(tables), on=['period', 'zone', 'day_type', 'hour'], how='left')
if test[['typical_minutes', 'safe_minutes']].isna().any().any():
    raise SystemExit("some test trips have no answer in the table")
test['table_typical'] = test['typical_minutes']
test['table_safe'] = test['safe_minutes']
test = test.drop(columns=['typical_minutes', 'safe_minutes'])
print("table answers added for", sorted(test['period'].unique()))


# ---- 3. fit the models and keep their answers (Python) ----

raised = {}


def keep(name, answers):
    """store a model's typical and safe time; a safe time below the typical time is raised to it"""
    typical, safe = answers[:, 0], answers[:, 1]
    raised[name] = int((safe < typical).sum())
    test[name + '_typical'] = typical
    test[name + '_safe'] = np.maximum(safe, typical)


def forest_answers(train, inputs_test):
    forest = RandomForestQuantileRegressor(**FOREST)
    forest.fit(train[FOREST_INPUTS], np.log(train['duration_minutes']))
    return np.exp(forest.predict(inputs_test[FOREST_INPUTS], quantiles=[0.5, 0.9]))


def catboost_answers(train, inputs_test, inputs):
    model = CatBoostRegressor(loss_function='MultiQuantile:alpha=0.5,0.9',
                              iterations=TRY_4['iterations'], learning_rate=TRY_4['learning_rate'],
                              depth=TRY_4['depth'], l2_leaf_reg=TRY_4['l2_leaf_reg'],
                              random_seed=1, verbose=0, allow_writing_files=False)
    categories = [column for column in ['zone', 'borough', 'month'] if column in inputs]
    model.fit(Pool(train[inputs], np.log(train['duration_minutes']), cat_features=categories))
    return np.exp(model.predict(Pool(inputs_test[inputs], cat_features=categories)))


test_mar_dec = test.assign(usual_minutes=test['usual_mar_dec'])
test_all = test.assign(usual_minutes=test['usual_all'])

keep('forest_tuned', forest_answers(train_mar_dec, test_mar_dec))
print("fitted forest_tuned", flush=True)
keep('cat_1', catboost_answers(train_mar_dec, test_mar_dec, CAT_INPUTS))
print("fitted cat_1", flush=True)
keep('cat_2', catboost_answers(train_all, test_all, CAT_INPUTS))
print("fitted cat_2", flush=True)
keep('cat_3', catboost_answers(train_all, test_all, CAT_INPUTS + ['month']))
print("fitted cat_3", flush=True)
raised['table'] = 0

print("trips where the safe time was raised to the typical time:", raised)
for model in MODELS:
    if test[[model + '_typical', model + '_safe']].isna().any().any():
        raise SystemExit(model + " has missing answers")


# ---- 4. score every trip ----

for model in MODELS:
    gap = test['duration_minutes'] - test[model + '_safe']
    test[model + '_error'] = (test['duration_minutes'] - test[model + '_typical']).abs()
    test[model + '_pinball'] = np.where(gap >= 0, 0.9 * gap, 0.1 * (-gap))
    test[model + '_within'] = np.where(gap <= 0, 100.0, 0.0)
test['borough_group'] = np.where(test['borough'].isin(['Brooklyn', 'Manhattan', 'Queens']), test['borough'], 'other')


# ---- 5. each scope: values and gaps with 95% ranges from redrawing whole days ----

def summarise(frame, scope):
    if len(frame) == 0:
        return [], []
    columns = {f'{model}_{column}': (f'{model}_{column}', 'sum') for model in MODELS for column in SCORES.values()}
    per_day = frame.groupby('day').agg(trips=('duration_minutes', 'size'), **columns)
    trips = per_day['trips'].to_numpy(dtype=float)
    if trips.sum() < SMALLEST_GROUP:
        return [], []
    picks = np.random.default_rng(1).integers(0, len(per_day), size=(1000, len(per_day)))
    redrawn_trips = trips[picks].sum(axis=1)

    def draw(values):
        low, high = np.quantile(values[picks].sum(axis=1) / redrawn_trips, [0.025, 0.975])
        return values.sum() / trips.sum(), low, high

    info = {'scope': scope, 'trips': int(trips.sum()), 'days': len(per_day)}
    value_rows, gap_rows = [], []
    for model in MODELS:
        for score, column in SCORES.items():
            value, low, high = draw(per_day[f'{model}_{column}'].to_numpy())
            value_rows.append({**info, 'model': model, 'score': score, 'value': value, 'low': low, 'high': high})
    for first, second in COMPARISONS:
        for score, column in SCORES.items():
            change = per_day[f'{first}_{column}'].to_numpy() - per_day[f'{second}_{column}'].to_numpy()
            gap, low, high = draw(change)
            gap_rows.append({**info, 'comparison': first + ' minus ' + second, 'score': score,
                             'gap': gap, 'low': low, 'high': high})
    return value_rows, gap_rows


scopes = [('March to September (headline)', test[test['month'].isin(HEADLINE_MONTHS)]),
          ('January to February (flagged)', test[test['month'].isin(JAN_FEB_MONTHS)])]
scopes += [(f'month {month:02d}', test[test['month'] == month]) for month in TEST_MONTHS]
headline = test[test['month'].isin(HEADLINE_MONTHS)]
for borough in ['Brooklyn', 'Manhattan', 'Queens', 'other']:
    scopes.append((f'headline, {borough}', headline[headline['borough_group'] == borough]))

all_values, all_gaps = [], []
for scope, frame in scopes:
    value_rows, gap_rows = summarise(frame, scope)
    all_values += value_rows
    all_gaps += gap_rows
values = pd.DataFrame(all_values)
gaps = pd.DataFrame(all_gaps)


def show_values(scope):
    part = values[values['scope'] == scope]
    if part.empty:
        print(scope, ": not shown (under", SMALLEST_GROUP, "trips)")
        return
    print()
    print(scope, "| trips", part['trips'].iloc[0], "| days", part['days'].iloc[0])
    table = part.pivot(index='score', columns='model', values='value').loc[list(SCORES), MODELS]
    print(table.round(3).to_string())


def show_gaps(scope, scores=None):
    part = gaps[gaps['scope'] == scope]
    if scores:
        part = part[part['score'].isin(scores)]
    print()
    print(scope, "| gaps with 95% ranges (below zero = the first one is lower)")
    print(part[['comparison', 'score', 'gap', 'low', 'high']].round(3).to_string(index=False))


print()
print("MODELS: cat_1 = CatBoost try 4 with the borough, March to December 2025, no month (the model in use);")
print("        cat_2 = the same, all of 2025, no month; cat_3 = cat_2 with the month as a category")
print()
print("=" * 100)
print("HEADLINE: MARCH TO SEPTEMBER 2026")
print("=" * 100)
show_values('March to September (headline)')
show_gaps('March to September (headline)')

print()
print("=" * 100)
print("JANUARY TO FEBRUARY 2026 (the March-December models have not seen these months)")
print("=" * 100)
show_values('January to February (flagged)')
show_gaps('January to February (flagged)')

print()
print("=" * 100)
print("MONTH BY MONTH (values; the 95% ranges are in the saved file)")
print("=" * 100)
for score in ['typical_error', 'pinball', 'within_safe_pct']:
    part = values[values['scope'].str.startswith('month') & (values['score'] == score)]
    table = part.pivot(index='scope', columns='model', values='value')[MODELS]
    table.insert(0, 'trips', part.drop_duplicates('scope').set_index('scope')['trips'])
    print()
    print(score)
    print(table.round(3).to_string())
for comparison in ['cat_1 minus forest_tuned', 'cat_1 minus table']:
    part = gaps[gaps['scope'].str.startswith('month') & (gaps['comparison'] == comparison)
                & gaps['score'].isin(['typical_error', 'pinball'])]
    print()
    print(comparison, "by month (below zero = cat_1 is lower)")
    print(part[['scope', 'score', 'gap', 'low', 'high']].round(3).to_string(index=False))

print()
print("=" * 100)
print("HEADLINE BY BOROUGH (a group under", SMALLEST_GROUP, "trips is not shown)")
print("=" * 100)
for borough in ['Brooklyn', 'Manhattan', 'Queens', 'other']:
    show_values(f'headline, {borough}')
    part = gaps[(gaps['scope'] == f'headline, {borough}')
                & gaps['comparison'].isin(['cat_1 minus table', 'cat_1 minus forest_tuned'])]
    if not part.empty:
        print(part[['comparison', 'score', 'gap', 'low', 'high']].round(3).to_string(index=False))


# ---- 6. save and record ----

test.to_parquet('data/processed/final_test_2026_predictions.parquet', index=False)
values.to_parquet('data/processed/final_test_2026_scores.parquet', index=False)
gaps.to_parquet('data/processed/final_test_2026_gaps.parquet', index=False)

mlflow.set_tracking_uri('sqlite:///mlflow.db')
mlflow.set_experiment('jfk-travel-time')
headline_values = values[values['scope'] == 'March to September (headline)']
for model in MODELS:
    with mlflow.start_run(run_name=f'final_test_2026 | {model} | March to September'):
        mlflow.log_param('model', model)
        mlflow.log_param('scope', 'March to September 2026')
        mlflow.log_param('trips', int(headline_values['trips'].iloc[0]))
        for row in headline_values[headline_values['model'] == model].itertuples():
            mlflow.log_metric(row.score, float(row.value))
print()
print("saved: final_test_2026_predictions, scores and gaps | MLflow: logged", len(MODELS), "runs")
