"""Checks on the cleaning rules (stage 4). Run from the repo root: python src/checks_cleaning.py

This script first runs src/clean.py, so it can use the tables that clean.py builds
(after_rule_1 ... after_rule_9, clean_trips, zones). It changes nothing in data/processed/.
"""

import numpy as np

exec(open("src/clean.py").read())

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)


# ---------------------------------------------------------------- 1
print()
print("=" * 70)
print("1. TINY-TRIP FARE RULE WITH OTHER LIMITS")
print("=" * 70)

base_rows = con.sql("SELECT count(*) FROM after_rule_5").fetchone()[0]
print("trips before the fare rule (after the slow-speed rule):", base_rows)


def fare_filter(miles_limit, allowance):
    if miles_limit is None:
        return "TRUE"
    return (f"(trip_distance >= {miles_limit} OR fare_amount <= "
            f"3.00 + 3.50 * trip_distance + 0.70 * duration_minutes + {allowance})")


def final_set_sql(miles_limit, allowance):
    return f"""
      SELECT PULocationID, duration_minutes
      FROM after_rule_5
      WHERE {fare_filter(miles_limit, allowance)}
        AND duration_minutes < 180
        AND fare_amount >= 0
        AND PULocationID NOT IN (264, 265)
    """


def zone_p90(miles_limit, allowance):
    return con.sql(f"""
      SELECT PULocationID, count(*) AS trips, quantile_cont(duration_minutes, 0.9) AS p90
      FROM ({final_set_sql(miles_limit, allowance)})
      GROUP BY PULocationID
    """).df()


baseline_zones = zone_p90(1, 0.70)
baseline_zones = baseline_zones[baseline_zones["trips"] >= 30][["PULocationID", "p90"]]
baseline_zones = baseline_zones.rename(columns={"p90": "baseline_p90"})

variants = [("no fare rule", None, None)]
for miles_limit in (0.5, 1, 2):
    for allowance in (0, 0.70, 2):
        variants.append((f"under {miles_limit} mi, +{allowance}", miles_limit, allowance))

table_rows = []
for name, miles_limit, allowance in variants:
    kept_by_fare = con.sql(
        f"SELECT count(*) FROM after_rule_5 WHERE {fare_filter(miles_limit, allowance)}"
    ).fetchone()[0]
    overall = con.sql(f"""
      SELECT count(*), median(duration_minutes), quantile_cont(duration_minutes, 0.9)
      FROM ({final_set_sql(miles_limit, allowance)})
    """).fetchone()
    zones_now = zone_p90(miles_limit, allowance)
    merged = baseline_zones.merge(zones_now[["PULocationID", "p90"]], on="PULocationID", how="left")
    diff = (merged["p90"] - merged["baseline_p90"]).abs()
    worst = merged.loc[diff.idxmax(), "PULocationID"] if diff.notna().any() else None
    table_rows.append({
        "variant": name,
        "removed by fare rule": base_rows - kept_by_fare,
        "trips left": overall[0],
        "typical": round(overall[1], 2),
        "safe": round(overall[2], 2),
        "zones moved >1 min": int((diff > 1).sum()),
        "zones moved >5 min": int((diff > 5).sum()),
        "largest move": round(diff.max(), 1),
        "zone": worst,
    })

print(pd.DataFrame(table_rows).to_string(index=False))
print(f"(zones compared: {len(baseline_zones)} with 30+ trips under the current rule; "
      "moves are in the safe time of the zone, in minutes)")


# ---------------------------------------------------------------- 2
print()
print("=" * 70)
print("2. INTERVALS: ALL TRIPS BEFORE AND AFTER CLEANING (whole days resampled)")
print("=" * 70)

later_conditions = " AND ".join(f"({condition})" for name, condition in rules[1:])
before = con.sql(f"""
  SELECT CAST(tpep_pickup_datetime AS DATE) AS day,
    duration_minutes,
    coalesce({later_conditions}, FALSE) AS kept
  FROM after_rule_1
  ORDER BY day
""").df()

print("trips after rule 1:", len(before), "| kept by all later rules:", int(before["kept"].sum()))

days = before["day"].to_numpy()
durations = before["duration_minutes"].to_numpy()
kept = before["kept"].to_numpy()

change_points = np.flatnonzero(days[1:] != days[:-1]) + 1
day_durations = np.split(durations, change_points)
day_kept = np.split(kept, change_points)
number_of_days = len(day_durations)
print("days:", number_of_days)


def stats(values):
    return np.median(values), np.percentile(values, 90)


observed_before = stats(durations)
observed_after = stats(durations[kept])

rng = np.random.default_rng(2026)
draws = []
for _ in range(1000):
    chosen = rng.integers(0, number_of_days, number_of_days)
    d = np.concatenate([day_durations[i] for i in chosen])
    k = np.concatenate([day_kept[i] for i in chosen])
    med_b, p90_b = stats(d)
    med_a, p90_a = stats(d[k])
    draws.append((med_b, p90_b, med_a, p90_a))
draws = np.array(draws)


def interval(column):
    low, high = np.percentile(draws[:, column], [2.5, 97.5])
    return f"{low:.2f} to {high:.2f}"


shift_median = draws[:, 2] - draws[:, 0]
shift_p90 = draws[:, 3] - draws[:, 1]

print(f"typical, after rule 1 only : {observed_before[0]:.2f}  (95% range {interval(0)})  n={len(durations)}")
print(f"typical, all rules         : {observed_after[0]:.2f}  (95% range {interval(2)})  n={int(kept.sum())}")
print(f"safe, after rule 1 only    : {observed_before[1]:.2f}  (95% range {interval(1)})  n={len(durations)}")
print(f"safe, all rules            : {observed_after[1]:.2f}  (95% range {interval(3)})  n={int(kept.sum())}")
print("shift in typical (all rules minus rule 1 only): "
      f"{observed_after[0] - observed_before[0]:+.2f}  "
      f"(95% range {np.percentile(shift_median, 2.5):+.2f} to {np.percentile(shift_median, 97.5):+.2f})")
print("shift in safe    (all rules minus rule 1 only): "
      f"{observed_after[1] - observed_before[1]:+.2f}  "
      f"(95% range {np.percentile(shift_p90, 2.5):+.2f} to {np.percentile(shift_p90, 97.5):+.2f})")


# ---------------------------------------------------------------- 3
print()
print("=" * 70)
print("3. VENDOR 7 REMOVAL BY ZONE AND HOUR (table after rule 1)")
print("=" * 70)

overall7 = con.sql("""
  SELECT count(*) AS trips,
    count(*) FILTER (WHERE VendorID = 7) AS vendor7,
    count(*) FILTER (WHERE VendorID = 7 AND duration_minutes <= 0) AS vendor7_zero
  FROM after_rule_1
""").fetchone()
print("all trips:", overall7[0], "| vendor 7:", overall7[1],
      "| vendor 7 with duration zero or less:", overall7[2])

by_hour = con.sql("""
  SELECT hour(tpep_pickup_datetime) AS hour, count(*) AS trips,
    count(*) FILTER (WHERE VendorID = 7) AS vendor7,
    round(100.0 * count(*) FILTER (WHERE VendorID = 7) / count(*), 2) AS pct
  FROM after_rule_1
  GROUP BY hour ORDER BY hour
""").df()
print("by pickup hour, share of trips that are vendor 7: lowest", by_hour["pct"].min(),
      "% | highest", by_hour["pct"].max(), "% at hour", int(by_hour.loc[by_hour["pct"].idxmax(), "hour"]))

print()
print("by pickup zone, zones with 30+ trips: ten highest shares")
by_zone = con.sql("""
  SELECT after_rule_1.PULocationID AS zone, any_value(zones.Zone) AS name,
    any_value(zones.Borough) AS borough,
    count(*) AS trips,
    count(*) FILTER (WHERE VendorID = 7) AS vendor7,
    round(100.0 * count(*) FILTER (WHERE VendorID = 7) / count(*), 1) AS pct,
    count(*) FILTER (WHERE duration_minutes > 0) AS trips_after_rule2
  FROM after_rule_1
  JOIN zones ON zones.LocationID = after_rule_1.PULocationID
  GROUP BY after_rule_1.PULocationID
  HAVING count(*) >= 30
  ORDER BY pct DESC
""").df()
print(by_zone.head(10).to_string(index=False))
print("zones with 30+ trips:", len(by_zone),
      "| zones whose trips fall below 30 after rule 2:", int((by_zone["trips_after_rule2"] < 30).sum()),
      "| zones with vendor 7 share over 10%:", int((by_zone["pct"] > 10).sum()))

print()
groups = con.sql("""
  SELECT PULocationID,
    CASE WHEN dayofweek(tpep_pickup_datetime) IN (0, 6) THEN 'weekend' ELSE 'weekday' END AS day_kind,
    hour(tpep_pickup_datetime) AS hour,
    count(*) AS trips,
    count(*) FILTER (WHERE duration_minutes > 0) AS trips_after_rule2,
    count(*) FILTER (WHERE VendorID = 7) AS vendor7
  FROM after_rule_1
  GROUP BY ALL
""").df()
reportable_before = groups[groups["trips"] >= 30]
lost = reportable_before[reportable_before["trips_after_rule2"] < 30]
print("groups (zone x weekday or weekend x pickup hour) with 30+ trips before rule 2:", len(reportable_before),
      "| of those, below 30 after rule 2:", len(lost),
      "| trips in those groups:", int(lost["trips"].sum()))
share = reportable_before["vendor7"] / reportable_before["trips"]
print("groups where vendor 7 is over 20% of trips:", int((share > 0.20).sum()))


# ---------------------------------------------------------------- 4
print()
print("=" * 70)
print("4. QUEENS FALLBACK WITH AND WITHOUT LAGUARDIA (cleaned trips, 2025 pooled)")
print("=" * 70)

queens = con.sql("""
  SELECT clean_trips.PULocationID AS zone_id, zones.Zone AS zone_name, clean_trips.duration_minutes
  FROM clean_trips
  JOIN zones ON zones.LocationID = clean_trips.PULocationID
  WHERE zones.Borough = 'Queens'
""").df()
laguardia_id = int(con.sql("SELECT LocationID FROM zones WHERE Zone = 'LaGuardia Airport'").fetchone()[0])
print("Queens trips:", len(queens), "| LaGuardia zone id:", laguardia_id,
      "| LaGuardia trips:", int((queens["zone_id"] == laguardia_id).sum()))

zone_ids = queens["zone_id"].to_numpy()
zone_durations = queens["duration_minutes"].to_numpy()

rows4 = []
for zone_id in np.unique(zone_ids):
    own = zone_durations[zone_ids == zone_id]
    if zone_id == laguardia_id or len(own) < 50:
        continue
    with_laguardia = zone_durations[zone_ids != zone_id]
    without_laguardia = zone_durations[(zone_ids != zone_id) & (zone_ids != laguardia_id)]
    rows4.append({
        "zone": int(zone_id), "trips": len(own),
        "own_median": np.median(own), "own_p90": np.percentile(own, 90),
        "with_median": np.median(with_laguardia), "with_p90": np.percentile(with_laguardia, 90),
        "without_median": np.median(without_laguardia), "without_p90": np.percentile(without_laguardia, 90),
    })
frame = pd.DataFrame(rows4)
frame["band"] = np.where(frame["trips"] < 200, "50-199 trips", "200+ trips")


def summarise(group):
    result = {"zones": len(group)}
    for statistic in ("median", "p90"):
        for answer in ("with", "without"):
            gap = group[f"{answer}_{statistic}"] - group[f"own_{statistic}"]
            result[f"{statistic} {answer} LGA: typical gap"] = round(gap.abs().median(), 1)
            result[f"{statistic} {answer} LGA: % off >10 min"] = round(100 * (gap.abs() > 10).mean(), 1)
            result[f"{statistic} {answer} LGA: % too short >10"] = round(100 * (gap < -10).mean(), 1)
    return pd.Series(result)


summary = pd.concat(
    [summarise(frame).rename("all zones with 50+")]
    + [summarise(group).rename(name) for name, group in frame.groupby("band")],
    axis=1,
)
print(summary.to_string())

rng2 = np.random.default_rng(7)
closer_p90 = (frame["with_p90"] - frame["own_p90"]).abs() - (frame["without_p90"] - frame["own_p90"]).abs()
closer_median = (frame["with_median"] - frame["own_median"]).abs() - (frame["without_median"] - frame["own_median"]).abs()
for label, values in (("P90", closer_p90.to_numpy()), ("median", closer_median.to_numpy())):
    means = [rng2.choice(values, len(values)).mean() for _ in range(5000)]
    print(f"mean of (gap with LGA minus gap without LGA), {label}: {values.mean():+.2f} min "
          f"(95% range {np.percentile(means, 2.5):+.2f} to {np.percentile(means, 97.5):+.2f}), "
          f"over {len(values)} zones; positive = the answer without LaGuardia is closer")
