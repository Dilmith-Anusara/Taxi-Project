"""Where does CatBoost try 4 do badly? Checks by group, on saved predictions (no fitting).

Same checks and the same rules as checks_forest_groups.py, with try 4 in place of the tuned forest
(project-brief.md, 2026-12-16). April to August were the search months, so try 4 looks better
there than it should; September to December were not used.

Section A: time of day (the 12 time blocks of the baseline).
Section B: pickup borough. A borough with fewer than 100 test trips in a period is merged into 'other'.
Section C: how far below the zone's own usual time are the typical times, for Brooklyn, Manhattan, Queens?
Section D: zones, and rarely seen zones (under 30 training trips). Zones with under 100 test trips in a
period are grouped together. Extra flag for D: try 4's share within the safe time is more than 5 points
below the table's, over the whole 95% range, in both periods.

Weak spot, set before looking: a group where try 4 is worse than the table or linear_interaction by
more than 0.01 on typical error or pinball, over the whole 95% range, in BOTH April-August and
September-December.

Added by Claude, not a rule set beforehand, shown for information only: try 4 minus the tuned forest in
each group, since try 4 now replaces the forest.
Check at the start of each section: the table, linear and tuned forest numbers must match the ones of
checks_forest_groups.py, since only the model in focus changed.
"""
import duckdb
import numpy as np
import pandas as pd

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
pd.set_option('display.max_rows', 200)

PERIODS = {'Apr-Aug': [4, 5, 6, 7, 8], 'Sep-Dec': [9, 10, 11, 12]}
MODELS = {'table': 'table', 'linear': 'interaction', 'forest_tuned': 'forest_tuned', 'try_4': 'try_4'}   # name: column prefix
FOCUS = 'try_4'
OTHERS = ['table', 'linear', 'forest_tuned']
MARGIN = 0.01
SMALLEST_GROUP = 100

con = duckdb.connect()


# ---- 1. the saved predictions, with the hour and day type of each trip put back ----

con.sql("""
  CREATE TABLE trips AS
  SELECT month(tpep_pickup_datetime) AS month,
         hour(tpep_pickup_datetime) AS hour,
         day_type,
         PULocationID AS zone,
         duration_minutes,
         tpep_pickup_datetime AS pickup
  FROM read_parquet('data/processed/trips_2025.parquet')
  WHERE day_type IN ('weekday', 'weekend')
""")

ANSWER_COLUMNS = ['fold', 'day', 'zone', 'duration_minutes',
                  'table_typical', 'table_safe', 'interaction_typical', 'interaction_safe',
                  'forest_tuned_typical', 'forest_tuned_safe', 'try_4_typical', 'try_4_safe']
saved = pd.concat([
    pd.read_parquet('data/processed/catboost_try4_apr_aug_predictions_2025.parquet')[ANSWER_COLUMNS],
    pd.read_parquet('data/processed/catboost_winner_predictions_2025.parquet')[ANSWER_COLUMNS],
], ignore_index=True)

# the same trips, in the same order, as when the predictions were made
TEST_TRIPS_QUERY = """
  WITH zone_usual AS (
    SELECT zone, median(duration_minutes) AS usual_minutes, count(*) AS train_trips
    FROM trips
    WHERE month >= 3 AND month < $test_month          -- training months only
    GROUP BY zone
  )
  SELECT t.hour, t.day_type, t.zone, t.duration_minutes, u.usual_minutes, u.train_trips
  FROM trips AS t
  JOIN zone_usual AS u ON u.zone = t.zone
  WHERE t.month = $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""

parts = []
for period, months in PERIODS.items():
    for month in months:
        test = con.execute(TEST_TRIPS_QUERY, {'test_month': month}).df()
        fold = saved[saved['fold'] == month].reset_index(drop=True)
        same_trips = (len(fold) == len(test)
                      and (fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                      and (fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
        if not same_trips:
            raise SystemExit(f"month {month}: the trips do not line up with the saved predictions")
        fold['hour'] = test['hour']
        fold['day_type'] = test['day_type']
        fold['usual_minutes'] = test['usual_minutes']
        fold['train_trips'] = test['train_trips']
        fold['period'] = period
        parts.append(fold)
trips = pd.concat(parts, ignore_index=True)

# one row per trip and model
long_parts = []
for model, prefix in MODELS.items():
    part = trips[['period', 'day', 'day_type', 'hour', 'zone', 'train_trips', 'duration_minutes']].copy()
    part['model'] = model
    part['typical'] = trips[prefix + '_typical']
    part['safe'] = trips[prefix + '_safe']
    long_parts.append(part)
con.register('answers', pd.concat(long_parts, ignore_index=True))


# ---- 2. label each trip with its time block and borough, and add up by group and day (SQL) ----

con.sql("""
  CREATE VIEW labelled AS
  SELECT a.*, z.Borough AS borough,
    CASE
      WHEN day_type = 'weekday' AND hour <= 4  THEN 'weekday 00-04'
      WHEN day_type = 'weekday' AND hour <= 6  THEN 'weekday 05-06'
      WHEN day_type = 'weekday' AND hour <= 11 THEN 'weekday 07-11'
      WHEN day_type = 'weekday' AND hour <= 13 THEN 'weekday 12-13'
      WHEN day_type = 'weekday' AND hour <= 17 THEN 'weekday 14-17'
      WHEN day_type = 'weekday' AND hour <= 19 THEN 'weekday 18-19'
      WHEN day_type = 'weekday'                THEN 'weekday 20-23'
      WHEN hour <= 9  THEN 'weekend 00-09'
      WHEN hour <= 11 THEN 'weekend 10-11'
      WHEN hour <= 17 THEN 'weekend 12-17'
      WHEN hour <= 20 THEN 'weekend 18-20'
      ELSE 'weekend 21-23'
    END AS time_block
  FROM answers AS a
  LEFT JOIN read_parquet('data/processed/zones.parquet') AS z ON z.LocationID = a.zone
""")


def add_up(table, group_column):
    """one row per period, group, model and day"""
    return con.sql(f"""
      SELECT period, {group_column}, model, day,
             count(*) AS trips,
             sum(CASE WHEN duration_minutes <= typical THEN 100 ELSE 0 END) AS below_typical_pct,
             sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
             sum(abs(duration_minutes - typical)) AS typical_error,
             sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                      ELSE 0.1 * (safe - duration_minutes) END) AS pinball
      FROM {table}
      GROUP BY period, {group_column}, model, day
      ORDER BY period, {group_column}, model, day
    """).df()


# ---- 3. each group's values and gaps, with 95% ranges from redrawing whole days (Python) ----

def summarise(by_day, group_column):
    """one row per period, group and score: each model's value, and try 4's gaps to the other models"""
    rows = []
    for (period, group), part in by_day.groupby(['period', group_column]):
        totals = {model: part[part['model'] == model].reset_index(drop=True) for model in MODELS}
        trips_per_day = totals[FOCUS]['trips'].to_numpy()
        if trips_per_day.sum() < SMALLEST_GROUP:
            continue
        chosen = np.random.default_rng(1).integers(0, len(trips_per_day), size=(1000, len(trips_per_day)))
        redrawn_trips = trips_per_day[chosen].sum(axis=1)

        for score in ['below_typical_pct', 'within_safe_pct', 'typical_error', 'pinball']:
            row = {'period': period, group_column: group, 'score': score,
                   'trips': int(trips_per_day.sum()), 'days': len(trips_per_day)}
            for model in MODELS:
                row[model] = totals[model][score].sum() / trips_per_day.sum()
            values = totals[FOCUS][score].to_numpy()
            row['try4_low'], row['try4_high'] = np.quantile(values[chosen].sum(axis=1) / redrawn_trips,
                                                            [0.025, 0.975])
            for other in OTHERS:
                change = values - totals[other][score].to_numpy()
                low, high = np.quantile(change[chosen].sum(axis=1) / redrawn_trips, [0.025, 0.975])
                row['gap_' + other] = change.sum() / trips_per_day.sum()
                row['gap_' + other + '_low'] = low
                row['gap_' + other + '_high'] = high
            rows.append(row)
    return pd.DataFrame(rows)


def check_against_forest_groups(result, group_column, file_name):
    """the table, linear and tuned forest numbers must be the ones of checks_forest_groups.py"""
    old = pd.read_parquet('data/processed/' + file_name)
    old = old[old[group_column].notna()]
    joined = result.merge(old, on=['period', group_column, 'score'], suffixes=('', '_old'))
    if len(joined) != len(result):
        print("CHECK:", group_column, "| groups do not match the earlier forest check:",
              len(result), "rows now,", len(joined), "matched")
        return
    biggest = max((joined[model] - joined[model + '_old']).abs().max() for model in OTHERS)
    print("CHECK:", group_column, "| table, linear and tuned forest numbers against the forest check:",
          "same" if biggest < 1e-9 else f"DIFFERENT (largest difference {biggest:.6f})")


def show(result, group_column):
    for score, title in [('below_typical_pct', 'share at or below the TYPICAL time (target 50%)'),
                         ('within_safe_pct', 'share within the SAFE time (target 90%)')]:
        part = result[result['score'] == score]
        print()
        print(title, "| try4_low and try4_high = try 4's 95% range")
        print(part[['period', group_column, 'trips', 'days', 'table', 'linear', 'forest_tuned', 'try_4',
                    'try4_low', 'try4_high']].round(1).to_string(index=False))

    for score in ['typical_error', 'pinball']:
        part = result[result['score'] == score]
        print()
        print(score, "| try 4 minus the other model (below zero = try 4 is better)")
        print(part[['period', group_column, 'gap_table', 'gap_table_low', 'gap_table_high',
                    'gap_linear', 'gap_linear_low', 'gap_linear_high']].round(3).to_string(index=False))
        print()
        print(score, "| try 4 minus the tuned forest (information only, not a rule)")
        print(part[['period', group_column, 'gap_forest_tuned', 'gap_forest_tuned_low',
                    'gap_forest_tuned_high']].round(3).to_string(index=False))

    errors = result[result['score'].isin(['typical_error', 'pinball'])]
    print()
    found = False
    for other in ['table', 'linear']:
        worse = errors[errors['gap_' + other + '_low'] > MARGIN]
        periods_per_group = worse.groupby([group_column, 'score'])['period'].nunique()
        for group, score in periods_per_group[periods_per_group == len(PERIODS)].index:
            print("WEAK SPOT:", group, "|", score, "| worse than", other, "in both periods")
            found = True
    if not found:
        print("WEAK SPOTS: none by the rule set beforehand")

    # information only: the whole range above zero against the tuned forest in both periods
    above = errors[errors['gap_forest_tuned_low'] > 0]
    periods_per_group = above.groupby([group_column, 'score'])['period'].nunique()
    both = list(periods_per_group[periods_per_group == len(PERIODS)].index)
    print("information only, worse than the tuned forest (whole range above zero) in both periods:",
          both if both else "none")


# ---- A. time of day ----

time_blocks = summarise(add_up('labelled', 'time_block'), 'time_block')
print()
print("A. TIME OF DAY")
check_against_forest_groups(time_blocks, 'time_block', 'forest_check_time_blocks_2025.parquet')
show(time_blocks, 'time_block')
time_blocks.to_parquet('data/processed/catboost_check_time_blocks_2025.parquet', index=False)
print()
print("saved: catboost_check_time_blocks_2025.parquet")


# ---- B. borough ----

borough_sizes = con.sql("""
  SELECT coalesce(borough, 'not listed') AS borough,
         count(*) FILTER (WHERE period = 'Apr-Aug') AS trips_apr_aug,
         count(*) FILTER (WHERE period = 'Sep-Dec') AS trips_sep_dec
  FROM labelled
  WHERE model = 'try_4'
  GROUP BY ALL
  ORDER BY trips_apr_aug DESC
""").df()
big_enough = borough_sizes[(borough_sizes['trips_apr_aug'] >= SMALLEST_GROUP)
                           & (borough_sizes['trips_sep_dec'] >= SMALLEST_GROUP)]['borough']
con.register('big_boroughs', big_enough.to_frame())

con.sql("""
  CREATE VIEW by_borough AS
  SELECT l.* EXCLUDE (borough),
         CASE WHEN b.borough IS NULL THEN 'other (small)' ELSE b.borough END AS borough_group
  FROM labelled AS l
  LEFT JOIN big_boroughs AS b ON b.borough = l.borough
""")

boroughs = summarise(add_up('by_borough', 'borough_group'), 'borough_group')
print()
print("B. BOROUGH")
check_against_forest_groups(boroughs, 'borough_group', 'forest_check_boroughs_2025.parquet')
print()
print("test trips per borough (under", SMALLEST_GROUP, "in a period = merged into 'other (small)')")
print(borough_sizes.to_string(index=False))
show(boroughs, 'borough_group')
boroughs.to_parquet('data/processed/catboost_check_boroughs_2025.parquet', index=False)
print()
print("saved: catboost_check_boroughs_2025.parquet")


# ---- C. how far below the zone's own usual time are the typical times? ----

con.register('trip_answers', trips)

pull_by_day = con.sql("""
  SELECT t.period, z.Borough AS borough, t.day,
         count(*) AS trips,
         sum(t.table_typical - t.usual_minutes) AS table_minus_usual,
         sum(t.interaction_typical - t.usual_minutes) AS linear_minus_usual,
         sum(t.forest_tuned_typical - t.usual_minutes) AS forest_minus_usual,
         sum(t.try_4_typical - t.usual_minutes) AS try4_minus_usual
  FROM trip_answers AS t
  JOIN read_parquet('data/processed/zones.parquet') AS z ON z.LocationID = t.zone
  WHERE z.Borough IN ('Brooklyn', 'Manhattan', 'Queens')
  GROUP BY t.period, z.Borough, t.day
  ORDER BY t.period, z.Borough, t.day
""").df()

rows = []
for (period, borough), part in pull_by_day.groupby(['period', 'borough']):
    count = part['trips'].to_numpy()
    chosen = np.random.default_rng(1).integers(0, len(count), size=(1000, len(count)))
    row = {'period': period, 'borough': borough, 'trips': int(count.sum())}
    for name in ['table_minus_usual', 'linear_minus_usual', 'forest_minus_usual', 'try4_minus_usual']:
        row[name] = part[name].sum() / count.sum()
    for other, column in [('table', 'table_minus_usual'), ('forest', 'forest_minus_usual')]:
        change = (part['try4_minus_usual'] - part[column]).to_numpy()
        low, high = np.quantile(change[chosen].sum(axis=1) / count[chosen].sum(axis=1), [0.025, 0.975])
        row['try4_minus_' + other] = change.sum() / count.sum()
        row['try4_minus_' + other + '_low'], row['try4_minus_' + other + '_high'] = low, high
    rows.append(row)
pull = pd.DataFrame(rows)

print()
print("C. TYPICAL TIME MINUS THE ZONE'S USUAL TIME, average minutes (below zero = shorter than the zone's usual)")
print("   try4_minus_table and try4_minus_forest, with 95% ranges: how much lower try 4 is on the same trips")
print(pull.round(2).to_string(index=False))
pull.to_parquet('data/processed/catboost_check_brooklyn_2025.parquet', index=False)
print()
print("saved: catboost_check_brooklyn_2025.parquet")


# ---- D. rarely seen zones, then zone by zone ----

RARE_BELOW = 30           # training trips, as in the zone input comparison
SAFE_FLAG_POINTS = 5

con.sql(f"""
  CREATE VIEW by_rarity AS
  SELECT *, CASE WHEN train_trips < {RARE_BELOW} THEN 'rare' ELSE 'not rare' END AS rarity
  FROM labelled
""")
rare = summarise(add_up('by_rarity', 'rarity'), 'rarity')

# a zone is shown alone only if it has enough test trips in BOTH periods
con.sql(f"""
  CREATE VIEW by_zone AS
  WITH sizes AS (
    SELECT zone,
           count(*) FILTER (WHERE period = 'Apr-Aug') AS apr_aug,
           count(*) FILTER (WHERE period = 'Sep-Dec') AS sep_dec
    FROM labelled
    WHERE model = 'try_4'
    GROUP BY zone
  )
  SELECT l.*,
         CASE WHEN s.apr_aug >= {SMALLEST_GROUP} AND s.sep_dec >= {SMALLEST_GROUP}
              THEN z.Borough || ': ' || z.Zone
              ELSE 'all smaller zones' END AS zone_group
  FROM labelled AS l
  JOIN sizes AS s ON s.zone = l.zone
  LEFT JOIN read_parquet('data/processed/zones.parquet') AS z ON z.LocationID = l.zone
""")
zones = summarise(add_up('by_zone', 'zone_group'), 'zone_group')


def flags(result, group_column):
    """groups that break a rule in both periods, with the numbers behind each flag"""
    found = []
    for other in ['table', 'linear']:
        errors = result[result['score'].isin(['typical_error', 'pinball'])]
        worse = errors[errors['gap_' + other + '_low'] > MARGIN]
        for (group, score), part in worse.groupby([group_column, 'score']):
            if part['period'].nunique() == len(PERIODS):
                found.append(part.assign(rule=score + ' worse than ' + other, gap=part['gap_' + other],
                                         low=part['gap_' + other + '_low'], high=part['gap_' + other + '_high']))
    safe = result[(result['score'] == 'within_safe_pct') & (result['gap_table_high'] < -SAFE_FLAG_POINTS)]
    for group, part in safe.groupby(group_column):
        if part['period'].nunique() == len(PERIODS):
            found.append(part.assign(rule='within safe time below table', gap=part['gap_table'],
                                     low=part['gap_table_low'], high=part['gap_table_high']))
    if not found:
        return None
    table = pd.concat(found)
    return table[[group_column, 'rule', 'period', 'trips', 'gap', 'low', 'high']]


def print_flags(result, group_column):
    table = flags(result, group_column)
    print()
    if table is None:
        print("FLAGS: none by the rules set beforehand")
    else:
        print("FLAGS (broken in both periods; gap = try 4 minus the other model)")
        print(table.round(3).to_string(index=False))


print()
print("D1. RARELY SEEN ZONES (rare = under", RARE_BELOW, "training trips)")
check_against_forest_groups(rare, 'rarity', 'forest_check_zones_2025.parquet')
show(rare, 'rarity')
print_flags(rare, 'rarity')

named = zones[zones['zone_group'] != 'all smaller zones']
shares = named[named['score'].isin(['below_typical_pct', 'within_safe_pct'])]
print()
print("D2. ZONE BY ZONE")
check_against_forest_groups(zones, 'zone_group', 'forest_check_zones_2025.parquet')
print()
print("zones shown alone:", named['zone_group'].nunique())
print(zones[zones['score'] == 'pinball']
      .assign(kind=lambda x: np.where(x['zone_group'] == 'all smaller zones', 'all smaller zones', 'shown alone'))
      .groupby(['period', 'kind'])['trips'].sum().to_string())
print()
print("how try 4's shares are spread across the zones shown alone (each zone counted once)")
print(shares.groupby(['score', 'period'])['try_4'].quantile([0, 0.1, 0.25, 0.5, 0.75, 0.9, 1])
      .unstack().round(1).to_string())
print()
print("the 8 zones with the lowest share within the safe time, per period")
for period in PERIODS:
    part = named[(named['score'] == 'within_safe_pct') & (named['period'] == period)]
    print()
    print(period)
    print(part.nsmallest(8, 'try_4')[['zone_group', 'trips', 'table', 'linear', 'forest_tuned', 'try_4',
                                      'try4_low', 'try4_high']].round(1).to_string(index=False))
print_flags(zones, 'zone_group')

pd.concat([rare, zones]).to_parquet('data/processed/catboost_check_zones_2025.parquet', index=False)
print()
print("saved: catboost_check_zones_2025.parquet")
