"""Tune the forest (C with k = 0) on April to August 2025: the smallest box size, then the leaf cap.

Rules in project-brief.md (2026-12-14):
- test 30, 50 and 100; if 30 or 100 is still best on a score, also test 10 or 300;
- the typical time's size is picked by typical error, the safe time's by pinball;
- each starts at 30; another size needs a gain of more than 0.01 over the whole 95% range;
- if the typical time ends up above the safe time, the safe time is raised to it;
- leaf cap (trips each tree keeps from a box): take the smallest of 10, 30, 100, 300 and keep all
  whose whole 95% range is no more than 0.01 worse than keep all, on both scores.
"""
import pickle
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from quantile_forest import RandomForestQuantileRegressor

TEST_MONTHS = [4, 5, 6, 7, 8]
FIRST_SIZES = [30, 50, 100]
START_SIZE = 30
MARGIN = 0.01
NUMBER_OF_TREES = 100
INPUTS = ['usual_minutes', 'hour', 'is_weekend']
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
OLD_FOLDER = Path('data/processed/forest_answers')      # boxes 30 and 100, already fitted
NEW_FOLDER = Path('data/processed/box_size_answers')    # kept apart, so compare_zone_inputs.py still runs

con = duckdb.connect()


# ---- 1. the trips of each test month, with C (the zone's usual time) ----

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
  SELECT t.month, t.day, t.hour, t.is_weekend, t.zone, t.duration_minutes, u.usual_minutes
  FROM trips AS t
  JOIN zone_usual AS u ON u.zone = t.zone
  WHERE t.month >= 3 AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""

folds = {}
for test_month in TEST_MONTHS:
    data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
    folds[test_month] = (data[data['month'] < test_month], data[data['month'] == test_month])


# ---- 2. fit the forests of one box size (skips the ones already saved) ----

def answer_file(size, test_month, cap=None):
    if cap is not None:
        return NEW_FOLDER / f"box{size}_cap{cap}_month{test_month}_C_usual_k0.parquet"
    folder = OLD_FOLDER if size in (30, 100) else NEW_FOLDER
    return folder / f"box{size}_month{test_month}_C_usual_k0.parquet"


def fit_size(size, cap=None):
    for test_month in TEST_MONTHS:
        file = answer_file(size, test_month, cap)
        if file.exists():
            continue

        train, test = folds[test_month]
        forest = RandomForestQuantileRegressor(n_estimators=NUMBER_OF_TREES,
                                               min_samples_leaf=size,
                                               max_samples_leaf=cap,      # None = keep all trips
                                               random_state=1)
        forest.fit(train[INPUTS], train['duration_minutes'])
        answers = forest.predict(test[INPUTS], quantiles=[0.5, 0.9])

        result = test[['zone', 'duration_minutes']].copy()
        result['typical'] = answers[:, 0]
        result['safe'] = answers[:, 1]
        file.parent.mkdir(parents=True, exist_ok=True)
        unfinished_file = file.with_suffix('.tmp')
        result.to_parquet(unfinished_file, index=False)
        unfinished_file.replace(file)
        print("fitted box", size, "| cap", cap or "all", "| month", test_month, flush=True)


def read_answers(size, cap=None):
    """the saved answers of one box size and cap, next to the date of each trip"""
    parts = []
    for test_month in TEST_MONTHS:
        test = folds[test_month][1]
        saved = pd.read_parquet(answer_file(size, test_month, cap))

        same_trips = (len(saved) == len(test)
                      and (saved['zone'].to_numpy() == test['zone'].to_numpy()).all()
                      and (saved['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
        if not same_trips:
            raise SystemExit(f"box {size}, month {test_month}: the saved answers are for other trips")

        part = test[['day', 'duration_minutes']].copy()
        part['typical'] = saved['typical'].to_numpy()
        part['safe'] = saved['safe'].to_numpy()
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


# ---- 3. score: daily totals in SQL, ranges in Python ----

def score(answers):
    """value of each score, and 1,000 redrawn versions of it (whole days, with repeats)"""
    con.register('answers', answers)
    by_day = con.sql("""
      SELECT day,
             count(*) AS trips,
             sum(abs(duration_minutes - typical)) AS typical_error,
             sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                      ELSE 0.1 * (safe - duration_minutes) END) AS pinball,
             sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
             sum(safe) AS safe_minutes
      FROM answers
      GROUP BY day
      ORDER BY day
    """).df()

    # the same seed every time, so all sizes are compared on the same redrawn days
    chosen = np.random.default_rng(1).integers(0, len(by_day), size=(1000, len(by_day)))
    trips = by_day['trips'].to_numpy()

    value = {}
    redrawn = {}
    for name in SCORES:
        totals = by_day[name].to_numpy()
        value[name] = totals.sum() / trips.sum()
        redrawn[name] = totals[chosen].sum(axis=1) / trips[chosen].sum(axis=1)
    return value, redrawn


def show_scores(label, result):
    value, redrawn = result
    line = f"{label:10}"
    for name in SCORES:
        low, high = np.quantile(redrawn[name], [0.025, 0.975])
        line += f" | {name} {value[name]:.3f} ({low:.3f} to {high:.3f})"
    print(line)


# ---- 4. test 30, 50 and 100, then go one step further at an edge ----

results = {}
for size in FIRST_SIZES:
    fit_size(size)
    results[size] = score(read_answers(size))

best = []
for name in ['typical_error', 'pinball']:
    best.append(min(FIRST_SIZES, key=lambda size: results[size][0][name]))
extra_sizes = []
if 30 in best:
    extra_sizes.append(10)
if 100 in best:
    extra_sizes.append(300)
print("best of 30, 50, 100 (typical error, pinball):", best, "| also testing:", extra_sizes)

for size in extra_sizes:
    fit_size(size)
    results[size] = score(read_answers(size))

print()
print("SCORES, April to August, value (95% range)")
for size in sorted(results):
    show_scores(f"box {size}", results[size])


# ---- 5. apply the rules: one size for the typical time, one for the safe time ----

picked = {}
rows = []
for name, what in [('typical_error', 'typical'), ('pinball', 'safe')]:
    print()
    print(f"{what.upper()} TIME: {name} of each size minus box {START_SIZE} (below zero = better)")
    passing = []
    for size in sorted(results):
        if size == START_SIZE:
            continue
        difference = results[size][0][name] - results[START_SIZE][0][name]
        low, high = np.quantile(results[size][1][name] - results[START_SIZE][1][name], [0.025, 0.975])
        passes = high < -MARGIN
        print(f"  box {size:3}: {difference:+.3f} ({low:+.3f} to {high:+.3f}) | passes: {passes}")
        rows.append({'score': name, 'size': size, 'difference': difference,
                     'low': low, 'high': high, 'passes': passes})
        if passes:
            passing.append((results[size][0][name], size))
    picked[what] = min(passing)[1] if passing else START_SIZE
    print(f"  picked for the {what} time: box {picked[what]}")


# ---- 6. the two picked sizes together ----

typical_answers = read_answers(picked['typical'])
safe_answers = read_answers(picked['safe'])
combined = typical_answers[['day', 'duration_minutes', 'typical']].copy()
combined['safe'] = safe_answers['safe']

crossed = combined['typical'] > combined['safe']
combined.loc[crossed, 'safe'] = combined.loc[crossed, 'typical']

print()
print(f"RESULT: typical time from box {picked['typical']}, safe time from box {picked['safe']}")
print("trips where the safe time had to be raised to the typical time:", int(crossed.sum()),
      "of", len(combined))
show_scores("combined", score(combined))

pd.DataFrame(rows).to_parquet('data/processed/box_size_comparison_2025.parquet', index=False)
print("saved: box_size_comparison_2025.parquet")


# ---- 7. the leaf cap: how many trips each tree keeps from a box ----

CAPS = [10, 30, 100, 300, None]      # smallest first; None = keep all

if picked['typical'] != picked['safe']:
    raise SystemExit("the cap test assumes one box size for both numbers")
box = picked['typical']

print()
print(f"LEAF CAP, box {box}, April to August, value (95% range)")
cap_results = {}
for cap in CAPS:
    fit_size(box, cap)
    cap_results[cap] = score(read_answers(box, cap))
for cap in CAPS:
    show_scores(f"cap {cap or 'all'}", cap_results[cap])

# size and speed of one forest of each cap: the August one, which has the most training trips
train, test = folds[8]
model_mb = {}
seconds = {}
for cap in CAPS:
    start = time.time()
    forest = RandomForestQuantileRegressor(n_estimators=NUMBER_OF_TREES, min_samples_leaf=box,
                                           max_samples_leaf=cap, random_state=1)
    forest.fit(train[INPUTS], train['duration_minutes'])
    forest.predict(test[INPUTS], quantiles=[0.5, 0.9])
    seconds[cap] = time.time() - start
    model_mb[cap] = len(pickle.dumps(forest)) / 1e6

print()
print("each cap minus keep all (above zero = worse); passes if the whole range is at most +0.01")
cap_rows = []
passing = []
for cap in CAPS:
    line = f"cap {str(cap or 'all'):4}"
    passes = True
    for name in ['typical_error', 'pinball']:
        difference = cap_results[cap][0][name] - cap_results[None][0][name]
        low, high = np.quantile(cap_results[cap][1][name] - cap_results[None][1][name], [0.025, 0.975])
        passes = passes and high <= MARGIN
        line += f" | {name} {difference:+.3f} ({low:+.3f} to {high:+.3f})"
        cap_rows.append({'cap': str(cap or 'all'), 'score': name, 'difference': difference,
                         'low': low, 'high': high, 'model_mb': model_mb[cap], 'seconds': seconds[cap]})
    print(line + f" | model {model_mb[cap]:.1f} MB | {seconds[cap]:.1f} s | passes: {passes}")
    if passes:
        passing.append(cap)

chosen_cap = passing[0]              # CAPS runs from smallest to largest; keep all always passes
print()
print("RESULT: the leaf cap is", chosen_cap or "keep all")
pd.DataFrame(cap_rows).to_parquet('data/processed/leaf_cap_comparison_2025.parquet', index=False)
print("saved: leaf_cap_comparison_2025.parquet")
