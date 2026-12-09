# Power BI extension for the NYC taxi project

## Goal

Add a Python-to-Power BI handoff to the existing NYC yellow taxi project.
Python does all cleaning and writes clean Parquet files. Power BI reads those
files and shows travel time to JFK by pickup zone.

This is a small extension. Do not restructure the existing project. Fit into
the folder layout and naming that is already there.

## What to build (Claude Code)

One script, `clean.py` (or the equivalent location in the existing layout),
using Polars with lazy scanning.

Inputs:

- The one-month yellow taxi trip Parquet file already in the project
- `taxi_zone_lookup.csv` (TLC zone lookup)

Outputs, written to `clean/`:

| File | Grain | Columns |
|---|---|---|
| `trips.parquet` | one row per trip | `pickup_date`, `pickup_hour`, `PULocationID`, `DOLocationID`, `trip_distance`, `fare_amount`, `duration_min`, `is_to_jfk` |
| `zones.parquet` | one row per zone | `LocationID`, `Borough`, `Zone`, `service_zone` |
| `dates.parquet` | one row per date | `pickup_date`, `day_name`, `is_weekend` |

Derived columns:

- `duration_min` = dropoff minus pickup, in minutes
- `pickup_date`, `pickup_hour` from `tpep_pickup_datetime`
- `is_to_jfk` = `DOLocationID == 132` (JFK Airport)

Cleaning rules:

- Keep trips with `duration_min` between 1 and 180
- Keep trips with `trip_distance > 0` and `fare_amount > 0`
- Drop trips whose pickup date falls outside the file's month

Requirements:

- Keep `trips.parquet` at row level. Do not pre-aggregate, because Power BI
  measures need the rows to recompute under filters.
- Print row counts before and after cleaning, and how many rows each rule
  removed.
- The script must be rerunnable and overwrite its outputs.
- Check the actual column names in the trip file before relying on the ones
  above.

## What stays manual (Power BI Desktop)

Claude Code does not build the report. These steps are done by hand:

1. Get Data → Parquet, load the three files from `clean/`.
2. Model view: relate `trips[PULocationID]` to `zones[LocationID]`, and
   `trips[pickup_date]` to `dates[pickup_date]`.
3. Measures:

   ```
   Trips = COUNTROWS(trips)
   Median Duration = MEDIAN(trips[duration_min])
   Avg Fare = AVERAGE(trips[fare_amount])
   ```

4. One report page: bar chart of `Median Duration` by `zones[Zone]`, page
   filter `is_to_jfk = True`, slicers for `pickup_hour` and
   `dates[day_name]`, and a card showing `Trips`.

## Done when

- `clean.py` runs end to end and writes the three files.
- Changing a cleaning rule, rerunning the script, and clicking Refresh in
  Power BI changes the numbers in the report.
- The README has a short section describing the pipeline: raw data → 
  `clean.py` → `clean/*.parquet` → Power BI.

## Out of scope

- Scheduled refresh, gateways, or publishing to the Power BI service
- Any database
- New analysis beyond the JFK travel time question
