"""Clean the yellow taxi trips to JFK for one year. Run from the repo root: python src/clean.py 2025"""

import sys
import duckdb
import datetime

# The year to clean. "python src/clean.py 2026" cleans 2026. Without a year, 2025 is used.
data_year = sys.argv[1] if len(sys.argv) > 1 else "2025"
# Where to read the raw files and where to write the results. Without them, the project folders are used.
raw_folder = sys.argv[2] if len(sys.argv) > 2 else "data/raw"
processed_folder = sys.argv[3] if len(sys.argv) > 3 else "data/processed"
if not (data_year.isdigit() and len(data_year) == 4):
    raise SystemExit(f"the year must have four digits, for example 2025, not {data_year}")
print("year", data_year)

con = duckdb.connect()

# Step 2: check the needed columns of every file, before reading any trips.

expected_types = {
    "tpep_pickup_datetime": "TIMESTAMP",
    "tpep_dropoff_datetime": "TIMESTAMP",
    "PULocationID": "INTEGER",
    "DOLocationID": "INTEGER",
    "trip_distance": "DOUBLE",
    "fare_amount": "DOUBLE",
}

try:
    file_rows = con.sql(f"""
      SELECT DISTINCT file_name
      FROM parquet_schema('{raw_folder}/yellow_tripdata_{data_year}-*.parquet')
      ORDER BY file_name
    """).fetchall()
except duckdb.IOException:
    raise SystemExit(f"step 2, no files found for {data_year} in {raw_folder}/")
all_files = [row[0] for row in file_rows]

good_files = []
skipped_files = []

for file in all_files:
    problems = []

    for column, column_type in expected_types.items():
        try:
            con.sql(f"""
              SELECT count(CAST({column} AS {column_type}))
              FROM read_parquet('{file}')
            """).fetchone()
        except duckdb.Error as error:
            first_line = str(error).splitlines()[0]
            problems.append((column, first_line))

    if len(problems) == 0:
        good_files.append(file)
    else:
        skipped_files.append((file, problems))

print("step 2, files found", len(all_files))
print("step 2, files used", len(good_files))
print("step 2, files skipped", len(skipped_files))
for file, problems in skipped_files:
    for column, message in problems:
        print("  skipped", file, column, "|", message)

if len(good_files) == 0:
    raise SystemExit("step 2, no usable files, stopping")

# Step 1: read the good files, convert the needed columns, keep trips ending at JFK.

file_list_sql = ", ".join(f"'{file}'" for file in good_files)
cast_list_sql = ", ".join(
    f"CAST({column} AS {column_type}) AS {column}"
    for column, column_type in expected_types.items()
)

con.sql(f"""
  CREATE TABLE to_jfk AS
  SELECT * REPLACE ({cast_list_sql}),
    regexp_extract(filename, '{data_year}-[0-9][0-9]') AS file_month
  FROM read_parquet([{file_list_sql}], filename = true, union_by_name = true)
  WHERE DOLocationID = 132
""")

rows = con.sql("""SELECT count(*) FROM to_jfk""").fetchone()[0]
print("step 1, trips to JFK", rows)


# Step 3: correct the one-hour error of trips that cross a clock change.

def nth_sunday(year, month, n):
    first_day = datetime.date(year, month, 1)
    days_to_first_sunday = (6 - first_day.weekday()) % 7
    return first_day + datetime.timedelta(days=days_to_first_sunday + 7 * (n - 1))


year_rows = con.sql("""
  SELECT DISTINCT year(tpep_pickup_datetime)
  FROM to_jfk
  ORDER BY 1
""").fetchall()
years = [row[0] for row in year_rows]

spring_days = [nth_sunday(year, 3, 2) for year in years]
autumn_days = [nth_sunday(year, 11, 1) for year in years]

spring_days_sql = ", ".join(f"DATE '{day}'" for day in spring_days)
autumn_days_sql = ", ".join(f"DATE '{day}'" for day in autumn_days)

print("step 3, spring change days", spring_days)
print("step 3, autumn change days", autumn_days)

con.sql(f"""
  CREATE OR REPLACE TABLE to_jfk AS
  WITH with_fix AS (
    SELECT *,
      CASE
        WHEN CAST(tpep_pickup_datetime AS DATE) IN ({spring_days_sql})
         AND CAST(tpep_pickup_datetime AS TIME) < TIME '02:00:00'
         AND tpep_dropoff_datetime >= CAST(tpep_pickup_datetime AS DATE) + INTERVAL 3 HOUR
        THEN -60
        WHEN CAST(tpep_pickup_datetime AS DATE) IN ({autumn_days_sql})
         AND CAST(tpep_pickup_datetime AS TIME) >= TIME '01:00:00'
         AND CAST(tpep_pickup_datetime AS TIME) < TIME '02:00:00'
         AND tpep_dropoff_datetime < tpep_pickup_datetime
        THEN 60
        ELSE 0
      END AS clock_fix_minutes
    FROM to_jfk
  )
  SELECT *,
    date_diff('second', tpep_pickup_datetime, tpep_dropoff_datetime) / 60.0
      + clock_fix_minutes AS duration_minutes
  FROM with_fix
""")

rows = con.sql("""SELECT count(*) FROM to_jfk""").fetchone()[0]
print("step 3, trips after step 3", rows)

fixed = con.sql("""
  SELECT tpep_pickup_datetime, tpep_dropoff_datetime, trip_distance,
    clock_fix_minutes,
    round(duration_minutes - clock_fix_minutes, 1) AS clock_minutes,
    round(duration_minutes, 1) AS duration_minutes
  FROM to_jfk
  WHERE clock_fix_minutes <> 0
  ORDER BY tpep_pickup_datetime
""")
print("step 3, trips corrected", len(fixed))

# Step 4, part 1 (Python): the shortest straight-line distance from each zone to JFK, from the zone map.

import pandas as pd
import shapefile
from shapely.geometry import shape

reader = shapefile.Reader(f"{raw_folder}/taxi_zones/taxi_zones/taxi_zones.shp")

for item in reader.shapeRecords():
    if item.record["LocationID"] == 132:
        jfk_outline = shape(item.shape.__geo_interface__)

zone_rows = []

for item in reader.shapeRecords():
    zone_outline = shape(item.shape.__geo_interface__)
    feet = zone_outline.distance(jfk_outline)
    zone_rows.append({
        "LocationID": item.record["LocationID"],
        "zone": item.record["zone"],
        "borough": item.record["borough"],
        "min_miles": feet / 5280,
    })

zone_distance = pd.DataFrame(zone_rows)
con.register("zone_distance", zone_distance)

print("step 4, zones with a map distance", len(zone_distance))

# Step 4, part 2 (SQL): apply the rules in order. Each rule makes a new table, and we count the rows.

rules = [
    ("rule 1, starts and ends at JFK", "PULocationID <> 132"),
    ("rule 2, duration zero or less", "duration_minutes > 0"),
    ("rule 3, distance below the map minimum minus 0.5 mile", """
        NOT EXISTS (
          SELECT 1
          FROM zone_distance
          WHERE zone_distance.LocationID = PULocationID
            AND trip_distance < zone_distance.min_miles - 0.5
        )
    """),
    ("rule 3, speed of 60 mph or more", "trip_distance / (duration_minutes / 60.0) < 60"),
    ("rule 3, speed below 5 mph", "trip_distance / (duration_minutes / 60.0) >= 5"),
    ("rule 3, tiny trip with a fare above the ceiling", """
        trip_distance >= 1
        OR fare_amount <= 3.00 + 3.50 * trip_distance + 0.70 * duration_minutes + 0.70
    """),
    ("rule 4, duration 3 hours or more", "duration_minutes < 180"),
    ("rule 5, negative fare", "fare_amount >= 0"),
    ("rule 6, pickup zone 264 or 265", "PULocationID NOT IN (264, 265)"),
]

cleaning_log = []
previous_table = "to_jfk"
previous_rows = con.sql(f"SELECT count(*) FROM {previous_table}").fetchone()[0]
print("step 4, rows before the rules", previous_rows)

for number, (rule_name, keep_condition) in enumerate(rules, start=1):
    new_table = f"after_rule_{number}"

    con.sql(f"""
      CREATE OR REPLACE TABLE {new_table} AS
      SELECT *
      FROM {previous_table}
      WHERE {keep_condition}
    """)

    new_rows = con.sql(f"SELECT count(*) FROM {new_table}").fetchone()[0]
    removed_rows = previous_rows - new_rows

    cleaning_log.append((rule_name, removed_rows, new_rows))
    print("step 4,", rule_name, "| removed", removed_rows, "| left", new_rows)

    previous_table = new_table
    previous_rows = new_rows

# Step 5: mark holidays and high-fare trips. No rows are removed.

def nth_weekday(year, month, weekday, n):
    first_day = datetime.date(year, month, 1)
    days_to_first = (weekday - first_day.weekday()) % 7
    return first_day + datetime.timedelta(days=days_to_first + 7 * (n - 1))


def last_weekday(year, month, weekday):
    if month == 12:
        first_of_next_month = datetime.date(year + 1, 1, 1)
    else:
        first_of_next_month = datetime.date(year, month + 1, 1)
    last_day = first_of_next_month - datetime.timedelta(days=1)
    days_back = (last_day.weekday() - weekday) % 7
    return last_day - datetime.timedelta(days=days_back)


MONDAY = 0
THURSDAY = 3

year_rows = con.sql(f"""
  SELECT DISTINCT year(tpep_pickup_datetime)
  FROM {previous_table}
  ORDER BY 1
""").fetchall()
holiday_years = [row[0] for row in year_rows]

holiday_rows = []
for year in holiday_years:
    holiday_rows.append((datetime.date(year, 1, 1), "New Year's Day"))
    holiday_rows.append((nth_weekday(year, 1, MONDAY, 3), "Martin Luther King Jr. Day"))
    holiday_rows.append((nth_weekday(year, 2, MONDAY, 3), "Washington's Birthday"))
    holiday_rows.append((last_weekday(year, 5, MONDAY), "Memorial Day"))
    holiday_rows.append((datetime.date(year, 6, 19), "Juneteenth"))
    holiday_rows.append((datetime.date(year, 7, 4), "Independence Day"))
    holiday_rows.append((nth_weekday(year, 9, MONDAY, 1), "Labor Day"))
    holiday_rows.append((nth_weekday(year, 10, MONDAY, 2), "Columbus Day"))
    holiday_rows.append((datetime.date(year, 11, 11), "Veterans Day"))
    holiday_rows.append((nth_weekday(year, 11, THURSDAY, 4), "Thanksgiving Day"))
    holiday_rows.append((datetime.date(year, 12, 25), "Christmas Day"))

# A holiday on a Saturday is also marked on the Friday before it, and one on a Sunday
# also on the Monday after it (the day the government observes it).
observed_rows = []
for holiday_date, holiday_name in holiday_rows:
    if holiday_date.weekday() == 5:
        observed_rows.append((holiday_date - datetime.timedelta(days=1), holiday_name + " (observed)"))
    if holiday_date.weekday() == 6:
        observed_rows.append((holiday_date + datetime.timedelta(days=1), holiday_name + " (observed)"))
holiday_rows = holiday_rows + observed_rows

holidays = pd.DataFrame(holiday_rows, columns=["holiday_date", "holiday_name"])
if not holidays["holiday_date"].is_unique:
    raise SystemExit("step 5, two holidays fall on the same date")
con.register("holidays", holidays)

print("step 5, holiday dates", len(holidays))

con.sql(f"""
  CREATE OR REPLACE TABLE clean_trips AS
  SELECT trips.*,
    holidays.holiday_name,
    CASE
      WHEN holidays.holiday_name IS NOT NULL THEN 'holiday'
      WHEN dayofweek(trips.tpep_pickup_datetime) IN (0, 6) THEN 'weekend'
      ELSE 'weekday'
    END AS day_type,
    (trips.trip_distance >= 1
     AND trips.fare_amount > 3.00 + 3.50 * trips.trip_distance
                             + 0.70 * trips.duration_minutes + 0.70) AS high_fare
  FROM {previous_table} AS trips
  LEFT JOIN holidays
    ON CAST(trips.tpep_pickup_datetime AS DATE) = holidays.holiday_date
""")

rows = con.sql("SELECT count(*) FROM clean_trips").fetchone()[0]
print("step 5, trips in clean_trips", rows)

print()
print("trips by day type:")
con.sql("SELECT day_type, count(*) AS trips FROM clean_trips GROUP BY day_type ORDER BY day_type").show()

print("high-fare trips of 1 mile or more:")
con.sql("SELECT high_fare, count(*) AS trips FROM clean_trips GROUP BY high_fare ORDER BY high_fare").show()

# Step 6: save the finished tables to data/processed/ as Parquet files.

from pathlib import Path

output_folder = Path(processed_folder)
output_folder.mkdir(parents=True, exist_ok=True)

# Zones: the TLC zone list, plus each zone's shortest distance to JFK from the map.
con.sql(f"""
  CREATE OR REPLACE TABLE zones AS
  SELECT lookup.LocationID, lookup.Borough, lookup.Zone, lookup.service_zone,
    zone_distance.min_miles AS min_miles_to_jfk
  FROM read_csv('{raw_folder}/taxi_zone_lookup.csv') AS lookup
  LEFT JOIN zone_distance
    ON lookup.LocationID = zone_distance.LocationID
""")

# Dates: one row for every day of the years in the data.
first_day = datetime.date(min(holiday_years), 1, 1)
last_day = datetime.date(max(holiday_years), 12, 31)

con.sql(f"""
  CREATE OR REPLACE TABLE dates AS
  SELECT CAST(all_days.day AS DATE) AS date,
    dayname(all_days.day) AS day_name,
    holidays.holiday_name,
    CASE
      WHEN holidays.holiday_name IS NOT NULL THEN 'holiday'
      WHEN dayofweek(all_days.day) IN (0, 6) THEN 'weekend'
      ELSE 'weekday'
    END AS day_type
  FROM generate_series(DATE '{first_day}', DATE '{last_day}', INTERVAL 1 DAY) AS all_days(day)
  LEFT JOIN holidays
    ON CAST(all_days.day AS DATE) = holidays.holiday_date
""")

files_to_save = [
    ("clean_trips", f"trips_{data_year}"),
    ("zones", "zones"),
    ("dates", f"dates_{data_year}"),
]

for table_name, file_name in files_to_save:
    path = f"{processed_folder}/{file_name}.parquet"
    con.sql(f"COPY {table_name} TO '{path}' (FORMAT PARQUET)")
    saved_rows = con.sql(f"SELECT count(*) FROM read_parquet('{path}')").fetchone()[0]
    print("step 6, saved", path, "| rows", saved_rows)

# Step 7: the cleaning log has one row for each rule and each month, and a report on screen.

table_names = ["to_jfk"]
for number in range(1, len(rules) + 1):
    table_names.append(f"after_rule_{number}")

count_queries = []
for stage, table_name in enumerate(table_names):
    count_queries.append(f"""
      SELECT {stage} AS stage, file_month, count(*) AS rows_left
      FROM {table_name}
      GROUP BY file_month
    """)
counts_sql = " UNION ALL ".join(count_queries)

rule_names = pd.DataFrame(
    [(number, name) for number, (name, condition) in enumerate(rules, start=1)],
    columns=["rule_number", "rule_name"],
)
con.register("rule_names", rule_names)

con.sql(f"""
  CREATE OR REPLACE TABLE monthly_log AS
  WITH counts AS ({counts_sql}),
  months AS (
    SELECT DISTINCT file_month FROM to_jfk
  ),
  stages AS (
    SELECT unnest(range(0, {len(table_names)})) AS stage
  ),
  grid AS (
    SELECT months.file_month, stages.stage,
      coalesce(counts.rows_left, 0) AS rows_left
    FROM months
    CROSS JOIN stages
    LEFT JOIN counts
      ON counts.file_month = months.file_month
     AND counts.stage = stages.stage
  )
  SELECT after_stage.file_month,
    rule_names.rule_number,
    rule_names.rule_name,
    before_stage.rows_left AS rows_in,
    before_stage.rows_left - after_stage.rows_left AS rows_removed,
    after_stage.rows_left AS rows_out,
    CAST(NULL AS VARCHAR) AS note
  FROM grid AS after_stage
  JOIN grid AS before_stage
    ON before_stage.file_month = after_stage.file_month
   AND before_stage.stage = after_stage.stage - 1
  JOIN rule_names
    ON rule_names.rule_number = after_stage.stage
  ORDER BY after_stage.file_month, rule_names.rule_number
""")

# Files skipped in step 2 go into the same log, one row for each problem.
for file, problems in skipped_files:
    file_month = file.split("yellow_tripdata_")[1][:7]
    for column, message in problems:
        note = f"{column}: {message}".replace("'", "''")
        con.sql(f"""
          INSERT INTO monthly_log
          VALUES ('{file_month}', NULL, 'step 2, file skipped', NULL, NULL, NULL, '{note}')
        """)

con.sql(f"COPY monthly_log TO '{processed_folder}/cleaning_log_{data_year}.parquet' (FORMAT PARQUET)")

# The report on screen.
rows_in = con.sql("SELECT count(*) FROM to_jfk").fetchone()[0]

print()
print("step 7, report")
print("  files found", len(all_files), "| used", len(good_files), "| skipped", len(skipped_files))
print("  rows in (trips to JFK)", rows_in)

totals = con.sql("""
  SELECT rule_number, rule_name, sum(rows_removed) AS rows_removed
  FROM monthly_log
  WHERE rule_number IS NOT NULL
  GROUP BY rule_number, rule_name
  ORDER BY rule_number
""").fetchall()

for rule_number, rule_name, removed in totals:
    print("  ", rule_name, "| removed", removed)

print("  rows out", previous_rows)

# Checks. The script stops with a message if a number does not match.
for (log_name, log_removed, log_left), (rule_number, rule_name, removed) in zip(cleaning_log, totals):
    if log_removed != removed:
        raise SystemExit(f"step 7, mismatch for {rule_name}: {log_removed} against {removed}")

total_removed = sum(removed for rule_number, rule_name, removed in totals)
if rows_in - total_removed != previous_rows:
    raise SystemExit("step 7, rows in minus rows removed does not equal rows out")

trips_in_file = con.sql(f"SELECT count(*) FROM read_parquet('{processed_folder}/trips_{data_year}.parquet')").fetchone()[0]
if trips_in_file != previous_rows:
    raise SystemExit(f"step 7, trips_{data_year}.parquet does not hold the rows of the last table")

print("  checks passed")