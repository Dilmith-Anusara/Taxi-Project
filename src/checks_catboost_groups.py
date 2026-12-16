"""Does CatBoost fix the weak zones? Saved answers, April to August 2025 only (no fitting).

CatBoost version checked: one model per quantile, 800 trees (the lowest typical error of the first look;
its pinball is level with the other versions). Chosen before looking at any group result.

The same rules as for the tuned forest, but over April to August alone because CatBoost was not run on
September to December. A group is flagged if:
- typical error or pinball is worse than the table's or the linear model's by more than 0.01, over the whole
  95% range; or
- its share within the safe time is more than 5 points below the table's, over the whole 95% range.

The question, set before looking: of the groups flagged for the tuned forest, how many are no longer flagged
for CatBoost, and which groups are flagged for CatBoost but not for the tuned forest?
"""
import duckdb
import numpy as np
import pandas as pd

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
pd.set_option('display.max_rows', 200)

TEST_MONTHS = [4, 5, 6, 7, 8]
TREES = 800
MODELS = {'table': ('table_typical', 'table_safe'),
          'linear': ('interaction_typical', 'interaction_safe'),
          'forest_tuned': ('forest_tuned_typical', 'forest_tuned_safe'),
          'catboost': (f'separate_{TREES}_typical', f'separate_{TREES}_safe')}
MARGIN = 0.01
SAFE_FLAG_POINTS = 5
SMALLEST_GROUP = 100
RARE_BELOW = 30

# the zones flagged for the tuned forest in BOTH periods (reports/06-model.md)
FLAGGED_FOR_FOREST = ['Manhattan: Central Harlem', 'Manhattan: Central Harlem North', 'Manhattan: Alphabet City',
                      'Brooklyn: Crown Heights North', 'Brooklyn: East New York', 'Manhattan: West Village',
                      'Manhattan: East Village', 'Manhattan: Clinton West', 'Manhattan: Greenwich Village North',
                      'Manhattan: Greenwich Village South', 'Manhattan: Morningside Heights', 'Queens: Woodside']

con = duckdb.connect()


# ---- 1. the saved answers, with each trip's training-trip count for its zone put back ----

con.sql("""
  CREATE TABLE trips AS
  SELECT month(tpep_pickup_datetime) AS month, PULocationID AS zone, duration_minutes,
         tpep_pickup_datetime AS pickup
  FROM read_parquet('data/processed/trips_2025.parquet')
  WHERE day_type IN ('weekday', 'weekend')
""")
saved = con.sql("SELECT * FROM read_parquet('data/processed/catboost_separate_predictions_2025.parquet')").df()

TEST_TRIPS_QUERY = """
  WITH zone_counts AS (
    SELECT zone, count(*) AS train_trips FROM trips WHERE month >= 3 AND month < $test_month GROUP BY zone
  )
  SELECT t.zone, t.duration_minutes, c.train_trips
  FROM trips AS t
  JOIN zone_counts AS c ON c.zone = t.zone
  WHERE t.month = $test_month
  ORDER BY t.pickup, t.zone, t.duration_minutes
"""
parts = []
for month in TEST_MONTHS:
    test = con.execute(TEST_TRIPS_QUERY, {'test_month': month}).df()
    fold = saved[saved['fold'] == month].reset_index(drop=True)
    same_trips = (len(fold) == len(test)
                  and (fold['zone'].to_numpy() == test['zone'].to_numpy()).all()
                  and (fold['duration_minutes'].to_numpy() == test['duration_minutes'].to_numpy()).all())
    if not same_trips:
        raise SystemExit(f"month {month}: the trips do not line up with the saved answers")
    fold['train_trips'] = test['train_trips']
    parts.append(fold)
trips = pd.concat(parts, ignore_index=True)

long_parts = []
for model, (typical_column, safe_column) in MODELS.items():
    part = trips[['day', 'zone', 'train_trips', 'duration_minutes']].copy()
    part['model'] = model
    part['typical'] = trips[typical_column]
    part['safe'] = trips[safe_column]
    long_parts.append(part)
con.register('answers', pd.concat(long_parts, ignore_index=True))

con.sql("""
  CREATE VIEW labelled AS
  SELECT a.*, z.Borough AS borough, z.Borough || ': ' || z.Zone AS zone_name,
         CASE WHEN a.train_trips < 30 THEN 'rare' ELSE 'not rare' END AS rarity
  FROM answers AS a
  LEFT JOIN read_parquet('data/processed/zones.parquet') AS z ON z.LocationID = a.zone
""")


# ---- 2. add up by group and day (SQL) ----

def add_up(group_expression):
    return con.sql(f"""
      SELECT {group_expression} AS grp, model, day,
             count(*) AS trips,
             sum(CASE WHEN duration_minutes <= typical THEN 100 ELSE 0 END) AS below_typical_pct,
             sum(CASE WHEN duration_minutes <= safe THEN 100 ELSE 0 END) AS within_safe_pct,
             sum(abs(duration_minutes - typical)) AS typical_error,
             sum(CASE WHEN duration_minutes > safe THEN 0.9 * (duration_minutes - safe)
                      ELSE 0.1 * (safe - duration_minutes) END) AS pinball
      FROM labelled
      GROUP BY grp, model, day
      ORDER BY grp, model, day
    """).df()


# ---- 3. values, and gaps of one chosen model against the others, with 95% ranges (Python) ----

def summarise(by_day, focus):
    """one row per group and score: each model's value, and focus minus each other model"""
    rows = []
    for group, part in by_day.groupby('grp'):
        totals = {model: part[part['model'] == model].reset_index(drop=True) for model in MODELS}
        count = totals[focus]['trips'].to_numpy()
        if count.sum() < SMALLEST_GROUP:
            continue
        chosen = np.random.default_rng(1).integers(0, len(count), size=(1000, len(count)))
        redrawn_trips = count[chosen].sum(axis=1)
        for score in ['below_typical_pct', 'within_safe_pct', 'typical_error', 'pinball']:
            row = {'grp': group, 'score': score, 'trips': int(count.sum())}
            for model in MODELS:
                row[model] = totals[model][score].sum() / count.sum()
            for other in MODELS:
                if other == focus:
                    continue
                change = totals[focus][score].to_numpy() - totals[other][score].to_numpy()
                low, high = np.quantile(change[chosen].sum(axis=1) / redrawn_trips, [0.025, 0.975])
                row['gap_' + other] = change.sum() / count.sum()
                row['gap_' + other + '_low'] = low
                row['gap_' + other + '_high'] = high
            rows.append(row)
    return pd.DataFrame(rows)


def flagged_groups(result):
    """the groups that break a rule, with what they broke"""
    found = {}
    errors = result[result['score'].isin(['typical_error', 'pinball'])]
    for other in ['table', 'linear']:
        for row in errors[errors['gap_' + other + '_low'] > MARGIN].itertuples():
            found.setdefault(row.grp, []).append(f"{row.score} worse than {other}")
    safe = result[(result['score'] == 'within_safe_pct') & (result['gap_table_high'] < -SAFE_FLAG_POINTS)]
    for row in safe.itertuples():
        found.setdefault(row.grp, []).append('within safe time below table')
    return found


zone_by_day = add_up('zone_name')
for_forest = summarise(zone_by_day, 'forest_tuned')
for_catboost = summarise(zone_by_day, 'catboost')
flags_forest = flagged_groups(for_forest)
flags_catboost = flagged_groups(for_catboost)
shown_alone = set(for_forest['grp'])


# ---- 4. the answers ----

print("April to August, CatBoost = one model per quantile, 800 trees | zones with at least",
      SMALLEST_GROUP, "test trips:", len(shown_alone))

print()
print("1. BROOKLYN, RARE ZONES: share at or below typical (target 50%) and within safe (target 90%)")
for title, expression in [('borough', 'borough'), ('rarity', 'rarity')]:
    result = summarise(add_up(expression), 'catboost')
    result = result[result['grp'].isin(['Brooklyn', 'Manhattan', 'Queens', 'rare', 'not rare'])]
    shares = result[result['score'].isin(['below_typical_pct', 'within_safe_pct'])]
    print()
    print(shares[['grp', 'score', 'trips', 'table', 'linear', 'forest_tuned', 'catboost']].round(1).to_string(index=False))
    print("CatBoost minus the tuned forest, in points, with the 95% range:")
    for row in shares.itertuples():
        print(f"  {row.grp:10} {row.score:18} {row.gap_forest_tuned:+.1f} "
              f"({row.gap_forest_tuned_low:+.1f} to {row.gap_forest_tuned_high:+.1f})")

print()
print("2. THE", len(FLAGGED_FOR_FOREST), "ZONES FLAGGED FOR THE TUNED FOREST IN BOTH PERIODS")
missing = [z for z in FLAGGED_FOR_FOREST if z not in shown_alone]
if missing:
    raise SystemExit(f"zones not found or too small: {missing}")
rows = []
for name in FLAGGED_FOR_FOREST:
    safe = for_catboost[(for_catboost['grp'] == name) & (for_catboost['score'] == 'within_safe_pct')].iloc[0]
    error = for_catboost[(for_catboost['grp'] == name) & (for_catboost['score'] == 'typical_error')].iloc[0]
    pin = for_catboost[(for_catboost['grp'] == name) & (for_catboost['score'] == 'pinball')].iloc[0]
    rows.append({'zone': name, 'trips': safe['trips'],
                 'safe_table': safe['table'], 'safe_forest': safe['forest_tuned'], 'safe_catboost': safe['catboost'],
                 'error_vs_forest': error['gap_forest_tuned'], 'pinball_vs_forest': pin['gap_forest_tuned'],
                 'still_flagged': name in flags_catboost})
print("safe_* = share within the safe time (target 90%); *_vs_forest = CatBoost minus the tuned forest (below zero = CatBoost better)")
print(pd.DataFrame(rows).round(2).to_string(index=False))

print()
print("3. FLAGS BY THE SAME RULES, APRIL TO AUGUST ALONE")
print("flagged for the tuned forest:", len(flags_forest), "| flagged for CatBoost:", len(flags_catboost))
of_the_12 = [z for z in FLAGGED_FOR_FOREST if z in flags_forest]
print("of the", len(FLAGGED_FOR_FOREST), "zones flagged before,", len(of_the_12), "are flagged for the forest in April to August alone;",
      "still flagged for CatBoost:", len([z for z in of_the_12 if z in flags_catboost]),
      "| no longer flagged:", len([z for z in of_the_12 if z not in flags_catboost]))
print("flagged for CatBoost but not for the tuned forest:")
new = {zone: why for zone, why in flags_catboost.items() if zone not in flags_forest}
for zone, why in new.items():
    print("  ", zone, "|", "; ".join(sorted(set(why))))
if not new:
    print("   none")

pd.concat([for_forest.assign(focus='forest_tuned'), for_catboost.assign(focus='catboost')]).to_parquet(
    'data/processed/catboost_zone_check_2025.parquet', index=False)
print()
print("saved: catboost_zone_check_2025.parquet")
