# Stage 2: Getting the data

**Status:** 2025 downloaded. Most 2026 test months are still to be downloaded.
**Last updated:** 2026-11-29

*Draft written by Claude from the project record, not yet checked by the project owner. Decisions are the owner's. Numbers marked **†** were calculated by Claude outside the notebook.*

## Source

New York City Taxi and Limousine Commission (TLC), [trip record page](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page). The data is public. Column meanings are in `docs/data_dictionary_trip_records_yellow.pdf`.

| File | What it holds |
|---|---|
| `yellow_tripdata_YYYY-MM.parquet` | One row per yellow taxi trip, one file per month |
| `taxi_zone_lookup.csv` | 265 zone numbers with their zone and borough names **†** |
| `taxi_zones.zip` | Map outlines of 263 zones, in feet (added 2026-11-29) |

Files are saved in `data/raw/` and are never changed. A **Parquet** file is a compact table format that stores data column by column.

## What is downloaded

| Month (2025) | All trips **†** | Trips ending at JFK **†** |
|---|---|---|
| January | 3,475,226 | 30,938 |
| February | 3,577,543 | 27,193 |
| March | 4,145,257 | 38,572 |
| April | 3,970,553 | 39,668 |
| May | 4,591,845 | 48,292 |
| June | 4,322,960 | 43,386 |
| July | 3,898,963 | 36,368 |
| August | 3,574,091 | 36,670 |
| September | 4,251,015 | 39,640 |
| October | 4,428,699 | 41,390 |
| November | 4,181,444 | 36,907 |
| December | 4,305,006 | 38,376 |
| **Total** | **48,722,602** | **457,400** |

From 2026, only May is downloaded. It has not been explored.

## Checks

| Check | Result |
|---|---|
| Number of columns in each 2025 file **†** | 20 in all 12 |
| Pickup time, dropoff time, pickup zone and dropoff zone present, with one storage type each | Yes, in all 12 files |
| Zone map names and boroughs against the lookup file **†** | All 263 match |

## Decisions and reasons

| Date | Decision | Reason |
|---|---|---|
| 2026-10-31 | Use data from January 2025 onwards | Congestion pricing (a new charge for driving into central Manhattan) began on 5 January 2025, so training and test data share the same traffic rules. The first four days of January are still to be decided |
| 2026-11-01 | 2025 is for exploration and training; 2026 is for testing | Test data that has been explored can no longer give an honest score |
| 2026-11-29 | Add the TLC zone map | To check whether a trip's recorded distance is possible |

## Still open

- Download January to April and June to September 2026, by hand or with a script.
- Decide how to split the data into training and testing parts.

## Limits

- The zone is the only location recorded; the exact pickup point is unknown.
- Zones 264 (unknown) and 265 (outside New York City) have no map outline.
