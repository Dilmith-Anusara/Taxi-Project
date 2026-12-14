"""Compare ways of giving the pickup zone to the quantile forest (stage 6).

C: the zone's usual trip time. D: the zone's position and distance to JFK.
The rules for the comparison are in project-brief.md (2026-12-11 to 2026-12-13).

So far: section 1, the zone positions needed for D; section 2, the trips of each
test month with C (and D) attached; section 3, fit the forests and save their answers;
section 4, score them and apply the rules.
"""
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import shapefile
from quantile_forest import RandomForestQuantileRegressor
from shapely.geometry import shape

JFK_ZONE = 132
FEET_PER_MILE = 5280


# ---- section 1: the position of every zone (for D) ----

# 1a. centre point of each zone outline on the TLC map (the map is measured in feet)
reader = shapefile.Reader("data/raw/taxi_zones/taxi_zones/taxi_zones.shp")

centre_rows = []
for item in reader.shapeRecords():
    outline = shape(item.shape.__geo_interface__)
    centre = outline.centroid
    centre_rows.append({'zone': item.record['LocationID'],
                        'x_feet': centre.x,
                        'y_feet': centre.y})
centres = pd.DataFrame(centre_rows)

# 1b. measure from the centre of JFK, in miles
#     miles_east:  positive = east of JFK,  negative = west
#     miles_north: positive = north of JFK, negative = south
jfk = centres[centres['zone'] == JFK_ZONE].iloc[0]
centres['miles_east'] = (centres['x_feet'] - jfk['x_feet']) / FEET_PER_MILE
centres['miles_north'] = (centres['y_feet'] - jfk['y_feet']) / FEET_PER_MILE

# 1c. add the name and the distance to JFK that src/clean.py already worked out
zones = duckdb.sql("""
  SELECT LocationID AS zone,
         Zone AS zone_name,
         Borough AS borough,
         min_miles_to_jfk AS miles_to_jfk
  FROM read_parquet('data/processed/zones.parquet')
""").df()

zone_position = centres[['zone', 'miles_east', 'miles_north']].merge(zones, on='zone', how='left')

# 1d. checks: stop if something is wrong
if len(zone_position) != len(centres):
    raise SystemExit("the join changed the number of zones")
if zone_position['zone'].duplicated().any():
    raise SystemExit("a zone appears twice")
if zone_position[['miles_east', 'miles_north', 'miles_to_jfk']].isna().any().any():
    raise SystemExit("a zone has no position or no distance")

print("zones with a position:", len(zone_position))

examples = zone_position[zone_position['zone'].isin([132, 138, 1, 161])]
columns = ['zone', 'zone_name', 'miles_east', 'miles_north', 'miles_to_jfk']
print(examples[columns].sort_values('zone').round(1).to_string(index=False))


# ---- section 2: the trips of each test month, with C and D attached ----

TEST_MONTHS = [4, 5, 6, 7, 8]      # training is always March up to the month before
RARE_BELOW = 30                    # a zone with fewer training trips than this is "rare"

con = duckdb.connect()
con.register('zone_position', zone_position)

# 2a. the trips we use: weekdays and weekends, no holidays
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

# 2b. one query for one test month. $test_month is filled in by the loop below.
#     usual_k0 ... usual_k100 are the blends: (n * zone + k * borough) / (n + k)
FOLD_QUERY = """
  WITH training AS (
    SELECT t.zone, z.borough, t.duration_minutes
    FROM trips AS t
    JOIN zone_position AS z ON z.zone = t.zone
    WHERE t.month >= 3 AND t.month < $test_month
  ),
  per_zone AS (
    SELECT zone, borough, count(*) AS n, median(duration_minutes) AS zone_usual
    FROM training
    GROUP BY zone, borough
  ),
  per_borough AS (
    SELECT borough, median(duration_minutes) AS borough_usual
    FROM training
    GROUP BY borough
  ),
  zone_values AS (
    SELECT p.zone,
           p.n AS training_trips,
           p.zone_usual AS usual_k0,
           (p.n * p.zone_usual + 10 * b.borough_usual) / (p.n + 10) AS usual_k10,
           (p.n * p.zone_usual + 30 * b.borough_usual) / (p.n + 30) AS usual_k30,
           (p.n * p.zone_usual + 100 * b.borough_usual) / (p.n + 100) AS usual_k100,
           b.borough_usual AS usual_borough
    FROM per_zone AS p
    JOIN per_borough AS b ON b.borough = p.borough
  )
  SELECT t.month, t.day, t.hour, t.is_weekend, t.zone, t.duration_minutes,
         v.training_trips, v.usual_k0, v.usual_k10, v.usual_k30, v.usual_k100, v.usual_borough,
         z.miles_east, z.miles_north, z.miles_to_jfk
  FROM trips AS t
  JOIN zone_values AS v ON v.zone = t.zone       -- drops zones not seen in training
  JOIN zone_position AS z ON z.zone = t.zone
  WHERE t.month >= 3 AND t.month <= $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""

# the answers saved earlier, to check that we have the same test trips in the same order
saved = con.sql("""
  SELECT fold, zone, duration_minutes
  FROM read_parquet('data/processed/model_linear_interaction_predictions_2025.parquet')
""").df()

# 2c. run the query for each test month and split the result by time
folds = {}
for test_month in TEST_MONTHS:
    data = con.execute(FOLD_QUERY, {'test_month': test_month}).df()
    train = data[data['month'] < test_month]
    test = data[data['month'] == test_month]
    folds[test_month] = (train, test)

    saved_fold = saved[saved['fold'] == test_month]
    if len(saved_fold) != len(test):
        raise SystemExit("month " + str(test_month) + ": not the same number of test trips as before")
    if not (saved_fold['zone'].to_numpy() == test['zone'].to_numpy()).all():
        raise SystemExit("month " + str(test_month) + ": different zones than before")
    if not (saved_fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all():
        raise SystemExit("month " + str(test_month) + ": different durations than before")

    month_trips = con.execute("SELECT count(*) FROM trips WHERE month = $m", {'m': test_month}).fetchone()[0]
    print("test month", test_month,
          "| training trips", len(train),
          "| test trips", len(test),
          "| left out", month_trips - len(test),
          "| rare-zone test trips", (test['training_trips'] < RARE_BELOW).sum())

# 2d. look at the blend: the two zones with the fewest and the one with the most training trips (April)
april_train = folds[4][0]
one_row_per_zone = april_train.drop_duplicates('zone').sort_values(['training_trips', 'zone'])
examples = pd.concat([one_row_per_zone.head(2), one_row_per_zone.tail(1)])
columns = ['zone', 'training_trips', 'usual_k0', 'usual_k10', 'usual_k30', 'usual_k100', 'usual_borough']
print(examples[columns].merge(zones[['zone', 'zone_name']], on='zone').round(1).to_string(index=False))


# ---- section 3: fit the forests and save their answers ----

NUMBER_OF_TREES = 100
BOX_SIZES = [30, 100]          # smallest box; 50 is only added if these two disagree
C_COLUMNS = ['usual_k0', 'usual_k10', 'usual_k30', 'usual_k100', 'usual_borough']
POSITION_COLUMNS = ['miles_east', 'miles_north', 'miles_to_jfk']
OTHER_COLUMNS = ['hour', 'is_weekend']
ANSWER_FOLDER = Path('data/processed/forest_answers')

# 3a. the 11 forests: a name, and the columns each one sees
forests_to_fit = {}
for c_column in C_COLUMNS:
    forests_to_fit['C_' + c_column] = [c_column] + OTHER_COLUMNS
    forests_to_fit['both_' + c_column] = [c_column] + POSITION_COLUMNS + OTHER_COLUMNS
forests_to_fit['D'] = POSITION_COLUMNS + OTHER_COLUMNS

# 3b. fit every forest for every box size and test month
ANSWER_FOLDER.mkdir(parents=True, exist_ok=True)
total = len(BOX_SIZES) * len(TEST_MONTHS) * len(forests_to_fit)
number = 0

for box_size in BOX_SIZES:
    for test_month in TEST_MONTHS:
        train, test = folds[test_month]

        for name, columns in forests_to_fit.items():
            number += 1
            answer_file = ANSWER_FOLDER / f"box{box_size}_month{test_month}_{name}.parquet"

            # already done in an earlier run? (delete the folder to fit everything again)
            if answer_file.exists():
                continue

            start = time.time()
            forest = RandomForestQuantileRegressor(n_estimators=NUMBER_OF_TREES,
                                                   min_samples_leaf=box_size,
                                                   max_samples_leaf=None,   # keep all trips
                                                   random_state=1)
            forest.fit(train[columns], train['duration_minutes'])
            answers = forest.predict(test[columns], quantiles=[0.5, 0.9])

            if (answers[:, 0] > answers[:, 1]).any():
                raise SystemExit(name + ": a typical time is above its safe time")

            result = test[['zone', 'duration_minutes']].copy()
            result['typical'] = answers[:, 0]
            result['safe'] = answers[:, 1]

            # write under a temporary name first, so a stopped run cannot leave half a file
            unfinished_file = answer_file.with_suffix('.tmp')
            result.to_parquet(unfinished_file, index=False)
            unfinished_file.replace(answer_file)

            print(f"{number} of {total} | box {box_size} | month {test_month} | {name} "
                  f"| {time.time() - start:.1f} s", flush=True)

print("forests saved:", len(list(ANSWER_FOLDER.glob('*.parquet'))), "of", total)


# ---- section 4: score the saved answers and apply the rules ----

MARGIN = 0.01                                    # minutes; a gain must be bigger than this
SCORES = ['typical_error', 'pinball', 'within_safe_pct', 'safe_minutes']
DECIDING = ['typical_error', 'pinball']          # the two scores the rules use

# 4a. the test trips of all five months, numbered 0, 1, 2 ... inside each month
test_parts = []
for test_month in TEST_MONTHS:
    test = folds[test_month][1]
    part = test[['month', 'day', 'zone', 'duration_minutes', 'training_trips']].copy()
    part['row'] = range(len(part))
    test_parts.append(part)
test_trips = pd.concat(test_parts, ignore_index=True)
test_trips['is_rare'] = test_trips['training_trips'] < RARE_BELOW
con.register('test_trips', test_trips)

# 4b. every saved answer in one view: the forests, then the table and linear_interaction (box 0)
con.sql(r"""
  CREATE VIEW all_answers AS
  SELECT regexp_extract(filename, 'box(\d+)_', 1)::INTEGER AS box,
         regexp_extract(filename, '_month(\d+)_', 1)::INTEGER AS month,
         regexp_extract(filename, '_month\d+_(.*)\.parquet', 1) AS model,
         file_row_number AS row,
         zone, duration_minutes, typical, safe
  FROM read_parquet('data/processed/forest_answers/*.parquet',
                    filename = true, file_row_number = true)

  UNION ALL
  SELECT 0, fold, 'table',
         row_number() OVER (PARTITION BY fold ORDER BY file_row_number) - 1,
         zone, duration_minutes, table_typical, table_safe
  FROM read_parquet('data/processed/model_linear_interaction_predictions_2025.parquet',
                    file_row_number = true)
  WHERE fold IN (4, 5, 6, 7, 8)

  UNION ALL
  SELECT 0, fold, 'linear_interaction',
         row_number() OVER (PARTITION BY fold ORDER BY file_row_number) - 1,
         zone, duration_minutes, interaction_typical, interaction_safe
  FROM read_parquet('data/processed/model_linear_interaction_predictions_2025.parquet',
                    file_row_number = true)
  WHERE fold IN (4, 5, 6, 7, 8)
""")

# 4c. score each trip and add up by day, once for all trips and once for rare-zone trips
day_scores = con.sql("""
  SELECT a.box, a.model, s.trips_used, t.month, t.day,
         count(*) AS trips,
         sum(abs(a.duration_minutes - a.typical)) AS typical_error,
         sum(CASE WHEN a.duration_minutes > a.safe
                  THEN 0.9 * (a.duration_minutes - a.safe)
                  ELSE 0.1 * (a.safe - a.duration_minutes) END) AS pinball,
         sum(CASE WHEN a.duration_minutes <= a.safe THEN 100 ELSE 0 END) AS within_safe_pct,
         sum(a.safe) AS safe_minutes
  FROM all_answers AS a
  JOIN test_trips AS t
    ON t.month = a.month AND t.row = a.row
   AND t.zone = a.zone AND t.duration_minutes = a.duration_minutes
  CROSS JOIN (VALUES ('all'), ('rare')) AS s(trips_used)
  WHERE s.trips_used = 'all' OR t.is_rare
  GROUP BY a.box, a.model, s.trips_used, t.month, t.day
""").df()

# every model must have been scored on every test trip
trips_scored = day_scores[day_scores['trips_used'] == 'all'].groupby(['box', 'model'])['trips'].sum()
if len(trips_scored) != 2 * 11 + 2 or (trips_scored != len(test_trips)).any():
    raise SystemExit("some model was not scored on every test trip")

by_group = {}
for key, part in day_scores.groupby(['box', 'model', 'trips_used']):
    by_group[key] = part.set_index('day')
all_days = sorted(test_trips['day'].unique())
print()
print("scored:", len(trips_scored), "models |", len(test_trips), "test trips |",
      len(all_days), "days | rare-zone trips:", test_trips['is_rare'].sum())


# 4d. a score and 1,000 redrawn versions of it (whole days drawn at random, with repeats)
def scores_of(model, trips_used, days):
    box, name = model
    part = by_group[(box, name, trips_used)].reindex(days, fill_value=0)
    trips = part['trips'].to_numpy()
    # the same seed every time, so two models are always compared on the same redrawn days
    chosen = np.random.default_rng(1).integers(0, len(days), size=(1000, len(days)))

    value = {}
    redrawn = {}
    for score in SCORES:
        totals = part[score].to_numpy()
        value[score] = totals.sum() / trips.sum()
        redrawn[score] = totals[chosen].sum(axis=1) / trips[chosen].sum(axis=1)
    return value, redrawn, int(trips.sum())


gap_rows = []


def gap(first, second, trips_used='all', days=all_days, period='Apr-Aug'):
    """first minus second, with a 95% range. Below zero means first is better (lower)."""
    first_value, first_redrawn, trips = scores_of(first, trips_used, days)
    second_value, second_redrawn, _ = scores_of(second, trips_used, days)

    result = {}
    for score in SCORES:
        difference = first_value[score] - second_value[score]
        low, high = np.quantile(first_redrawn[score] - second_redrawn[score], [0.025, 0.975])
        result[score] = (difference, low, high)
        gap_rows.append({'box': first[0], 'first': first[1], 'second_box': second[0],
                         'second': second[1], 'trips_used': trips_used, 'period': period,
                         'score': score, 'difference': difference, 'low': low, 'high': high,
                         'trips': trips, 'days': len(days)})
    return result


def beats(result):
    """better by more than the margin on both scores, over the whole range"""
    return all(result[score][2] < -MARGIN for score in DECIDING)


def not_worse(result):
    """not worse by more than the margin on either score, over the whole range"""
    return all(result[score][2] <= MARGIN for score in DECIDING)


def show(result):
    parts = []
    for score in DECIDING:
        difference, low, high = result[score]
        parts.append(f"{score} {difference:+.3f} ({low:+.3f} to {high:+.3f})")
    return " | ".join(parts)


# 4e. choose k, separately for C and for both, at each box size
print()
print("CHOOSING k: each k minus k = 0, on rare-zone trips (below zero = better)")
chosen = {}
for box in BOX_SIZES:
    for family in ['C', 'both']:
        start = (box, family + '_usual_k0')
        passing = []
        best_other = None

        for column in C_COLUMNS[1:]:
            challenger = (box, family + '_' + column)
            rare_gap = gap(challenger, start, 'rare')
            all_gap = gap(challenger, start, 'all')
            passes = beats(rare_gap) and not_worse(all_gap)
            print(f"box {box} {family:4} {column:14}", show(rare_gap), "| passes:", passes)

            rare_pinball = scores_of(challenger, 'rare', all_days)[0]['pinball']
            if passes:
                passing.append((rare_pinball, column))
            if best_other is None or rare_pinball < best_other[0]:
                best_other = (rare_pinball, column)

        chosen[(box, family)] = min(passing)[1] if passing else 'usual_k0'
        print(f"box {box} {family}: chosen {chosen[(box, family)]}")

        # the rule also asks for the gain by month: shown for the best k other than 0
        for test_month in TEST_MONTHS:
            days = sorted(test_trips.loc[test_trips['month'] == test_month, 'day'].unique())
            month_gap = gap((box, family + '_' + best_other[1]), start, 'rare', days,
                            'month ' + str(test_month))
            rare_trips = scores_of(start, 'rare', days)[2]
            print(f"    month {test_month}, {best_other[1]}, {rare_trips} rare trips:", show(month_gap))


# 4f. compare C, D and both at each box size
print()
print("C, D AND BOTH: all trips, April to August (below zero = the first is better)")
winners = {}
final_model = {}
for box in BOX_SIZES:
    c = (box, 'C_' + chosen[(box, 'C')])
    d = (box, 'D')
    both = (box, 'both_' + chosen[(box, 'both')])

    d_minus_c = gap(d, c)
    both_minus_c = gap(both, c)
    both_minus_d = gap(both, d)
    print(f"box {box} D minus C   :", show(d_minus_c))
    print(f"box {box} both minus C:", show(both_minus_c))
    print(f"box {box} both minus D:", show(both_minus_d))

    if beats(d_minus_c) and beats(both_minus_c):
        winners[box] = 'both' if beats(both_minus_d) else 'D'
    elif beats(d_minus_c):
        winners[box] = 'D'
    elif beats(both_minus_c):
        winners[box] = 'both'
    else:
        winners[box] = 'C'
    final_model[box] = {'C': c, 'D': d, 'both': both}[winners[box]]
    print(f"box {box}: winner by the rules = {winners[box]}")


# 4g. the levels of every chosen model, with ranges, next to the table and linear_interaction
print()
print("SCORES: all trips, April to August, value (95% range)")
models = [(0, 'table'), (0, 'linear_interaction')]
for box in BOX_SIZES:
    models += [(box, 'C_' + chosen[(box, 'C')]), (box, 'D'), (box, 'both_' + chosen[(box, 'both')])]

level_rows = []
for model in models:
    value, redrawn, trips = scores_of(model, 'all', all_days)
    line = f"box {model[0]:3} {model[1]:22}"
    for score in SCORES:
        low, high = np.quantile(redrawn[score], [0.025, 0.975])
        line += f" | {score} {value[score]:.3f} ({low:.3f} to {high:.3f})"
        level_rows.append({'box': model[0], 'model': model[1], 'score': score, 'value': value[score],
                           'low': low, 'high': high, 'trips': trips, 'days': len(all_days)})
    print(line)

print()
print("EACH WINNER against the table and linear_interaction")
for box in BOX_SIZES:
    for reference in ['table', 'linear_interaction']:
        print(f"box {box} {winners[box]} minus {reference}:", show(gap(final_model[box], (0, reference))))

print()
if winners[30] == winners[100]:
    print("RESULT: both box sizes pick", winners[30])
else:
    print("RESULT: box 30 picks", winners[30], "and box 100 picks", winners[100],
          "-> by the rules, fit box 50 next")

pd.DataFrame(level_rows).to_parquet('data/processed/forest_comparison_scores_2025.parquet', index=False)
pd.DataFrame(gap_rows).to_parquet('data/processed/forest_comparison_gaps_2025.parquet', index=False)
print("saved: forest_comparison_scores_2025.parquet and forest_comparison_gaps_2025.parquet")
