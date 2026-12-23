# NYC Yellow Taxi: Travel Time to JFK

Predicts a typical and a safe taxi time to JFK from 241 pickup zones, all but one of them in New York City. On 170,085 trips from 2026 that the model had never seen, **87.6% finished within the safe time** (target 90%).

Built from start to finish: data cleaning, baseline, model, tests, API and monthly monitoring.

**[Try it online](https://jfk-taxi-time.onrender.com)** · [One-page summary](reports/summary.md) · [Full write-up](reports/write-up.md) · [How to run](#how-to-run)

To try it, open the link, choose `POST /predict`, then "Try it out", paste the line below and click "Execute". Zone 230 is Times Square. The service sleeps when nobody uses it, so the first page can take a minute or more to open.

```json
{"zone": 230, "pickup_time": "2026-12-28T16:00:00"}
```

## Findings

All figures are for March to September 2026, which was kept aside and used once as the final test.

![Typical and safe taxi time from Manhattan to JFK by pickup hour](figures/typical-and-safe-time-by-hour.png)

- **Plan by the safe time.** For a weekday pickup in Manhattan from 15:00 to 18:59, the typical time is 70 minutes and the safe time is 88 (26,175 trips).
- **The safe time is close to its target, but not every month.** Overall 87.6% of trips finished within it (95% range 85.9 to 89.2). By month in 2026 it moved between 77% and 94%, with April to June below target.
- **The model helps most where trips are few.** Against a simple table of past trips, its average error is 1.1 minutes lower in Brooklyn (6,956 trips) and 0.6 in Queens (23,693), but about the same in Manhattan (139,177).
- **Weak spot:** on weekdays before 5:00, only 80.3% of trips finished within the safe time (7,675 trips).

The time covers the taxi ride only, from pickup to dropoff. There is no answer for public holidays. More limits are in the [write-up](reports/write-up.md#limitations).

## What is built

| Part | What it does | Tools |
|---|---|---|
| Cleaning | Applies a fixed list of rules and logs the rows each one removes | DuckDB (SQL), Python |
| Models | Compares a baseline table, linear models, forests and CatBoost | statsmodels, quantile-forest, CatBoost, Optuna, MLflow |
| Tests | 74 automated tests of the main rules and calculations | pytest |
| API | Returns both times for a zone and a pickup time ([online](https://jfk-taxi-time.onrender.com)) | FastAPI, Render |
| Monitoring | Checks each month's predictions and inputs, with a warning and an alarm level | Python, Evidently |

## How I worked with AI

I built this project with Claude, an AI assistant, and used it to learn as well as to work faster.

- **What I decided:** the question, the cleaning rules, the model to use, what the API refuses to answer, and the warning and alarm levels. For most choices Claude gave me options with their trade-offs and I picked one. The decisions are recorded with dates in [project-brief.md](project-brief.md).
- **What Claude did:** it explained methods, challenged my ideas, wrote the model scripts and much of the other code, and drafted the reports. From the pipeline stage on, I typed part of the code myself from examples it showed me.
- **How the work was checked:** 74 automated tests, small examples worked out by hand, and mistakes added on purpose to see whether the tests catch them. One check showed that two fits of the same model gave different answers, so the training was changed to make it repeatable. The 2026 test data was used once for the final test, and nothing in the model was tuned to it.

## Question

From each pickup area, at each time of day, how long does a yellow taxi usually take to reach JFK, and how much longer should a rider allow to arrive on time nine times out of ten?

- **Typical time:** median trip duration.
- **Safe time:** 90th percentile trip duration (a chosen threshold: late one trip in ten). In the summary table it is the larger of that figure with and without high-fare trips of 1 mile or more, when the second rests on at least 30 trips.
- **Buffer:** safe time minus typical time.

## Data

NYC TLC yellow taxi trip records, January 2025 to September 2026, from the [NYC TLC trip record page](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page). 2025 is used for exploration and training; 2026 is held out as test data. Download into `data/raw/`:

- `yellow_tripdata_YYYY-MM.parquet` for each month (direct links: `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_YYYY-MM.parquet`)
- `taxi_zone_lookup.csv`
- the taxi zone map, `https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip`, unzipped into `data/raw/taxi_zones/`

The `data/` folder is not committed.

Column definitions: see the TLC data dictionary in `docs/data_dictionary_trip_records_yellow.pdf`.

## How to run

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Run scripts from the repo root, e.g. `python src/clean.py 2025` (the year to clean; 2025 if left out). After cleaning, `python src/summary.py 2025` builds the baseline table and `python src/score_baseline.py 2025` scores it on later months. The models run next: `python src/model_linear.py`, then `python src/linear_interactions.py` (it reads the first one's saved predictions); each takes about 20 minutes. `mlflow ui --backend-store-uri sqlite:///mlflow.db` shows the recorded runs. `python src/run_all.py 2025` runs the tests, then cleaning, the baseline table and its scoring for one year. To fit the final model (CatBoost, March to December 2025), save it in MLflow and check it, run `python src/run_model.py` (about 4 minutes; it needs `python src/run_all.py 2025` first, and each run adds a new version of `jfk_travel_time` in `mlflow.db`; the alias `champion` moves to a version only after its check passes). The fit uses one thread so that two runs give the same answers. Run the tests alone with `python -m pytest`. To serve the model on your own machine, run `python -m uvicorn service:app --app-dir src` (it loads the model that the alias `champion` points to, so run `python src/run_model.py` first; start takes about 10 seconds). A copy of that model is in `model/`, so the service also runs without the MLflow database and without training: set the environment variable `MODEL_URI` to `model` first (in PowerShell, `$env:MODEL_URI = "model"`). `python src/export_model.py` makes the copy again after a new model becomes champion. `render.yaml` and `requirements-service.txt` are the settings and the short package list for running the service on Render. Open `http://127.0.0.1:8000/docs` to try `POST /predict`: send a pickup `zone`, a `pickup_time` such as `2026-12-24T15:00:00` and, optionally, a `time_zone` such as `Asia/Colombo`. The answer has the typical and the safe trip time in minutes; holidays, zones with no training trips and unclear time zones get a clear 422 error instead of an answer.

To check the model on a month of real trips, clean that year first (`python src/clean.py 2026`), then run these two scripts with the year and the month:

- `python src/monitor.py 2026 9` compares the predicted times with the real trip times. It prints six measures with their 95% ranges and saves them as one row per month in `data/processed/monitoring.csv`. Two measures have levels: the share of trips within the safe time (warning below 87%, alarm below 82%) and the average error (warning above 8.6 minutes, alarm above 9.3).
- `python src/input_report.py 2026 9` compares the month's pickup zones, hours and weekday or weekend mix with the months the model was fitted on, and saves a web page in `data/processed/` (made with Evidently).

The two answer different questions: the first shows whether the predictions are still good, the second whether the trips still look like the ones the model learned from. Neither splits the result by borough or compares the model with the baseline table.

`python src/make_figures.py` makes the figures and the table of findings from the saved results of the 2026 final test (`src/final_test_2026.py`).

Notebooks in `notebooks/` are numbered in reading order.

## Cleaning rules

Applied in this order. Row counts come from `src/clean.py`, run on all 12 files of 2025 on 2026-12-02; they equal the counts from the earlier exploration.

| # | Rule | Reason | Rows removed (2025) |
|---|---|---|---|
| 0 (correction) | Applied before every other rule. Subtract 60 minutes if a trip starts before 2:00 on the spring clock-change date and ends at 3:00 or later; add 60 minutes if it starts from 1:00 to 1:59 on the autumn date and ends earlier on the clock than it started | Durations come from clock times, and the clock moved by exactly one hour | None removed; 3 trips corrected (2 remain after rule 1) |
| 1 | Remove trips that both start and end at JFK (pickup zone 132 and dropoff zone 132) | The question is how long it takes to reach JFK from a pickup area; a rider already at JFK is not travelling there. Most of these trips also don't look like drives. | 108,208 of 457,400 trips to JFK (23.7%) |
| 2 | Remove trips with a duration of zero or less (dropoff at or before pickup) | The recorded duration is impossible, and duration is what the project predicts. | 3,094 of 349,192 remaining (0.9%); 346,098 left |
| 3 (distance check) | Remove trips whose recorded distance is more than 0.5 mile shorter than the straight line from the pickup zone to JFK, measured on the TLC taxi zone map | Roads cannot be shorter than a straight line. The 0.5-mile margin allows for small meter or map errors; it is a judgement call, and changing it to 0 or 1 mile changes few trips (6,993 or 6,650 removed) | 6,781 of 346,098 (2.0%); 339,317 left |
| 3 (speed check) | Remove trips whose average speed (distance divided by duration) is 60 mph or more | A whole-trip average that high is above the usual city highway limit, so it is very unlikely to be correct. The exact limit is a judgement call; 70 or 80 mph would remove 94 or 72 | 158 of 339,317 (0.05%); 339,159 left |
| 3 (slow-speed check) | Remove trips whose average speed is below 5 mph | Unlike trips from 5 to 10 mph, they don't become more common in the busy afternoon, and more than half last 2 hours or more, so they are more likely recording problems than real journeys | 550 of 339,159 (0.16%); 338,609 left |
| 3 (tiny-trip fare check) | Remove trips under 1 mile whose fare is more than 0.70 dollars above `3.00 + 3.50 × miles + 0.70 × minutes`, a generous ceiling from [TLC's standard meter rates](https://www.nyc.gov/site/tlc/passengers/taxi-fare.page) | The fare points to a much larger ride than the one recorded, so the recorded distance and time can't be trusted. The 1 mile and 0.70 dollars are judgement calls | 2,792 of 338,609 (0.82%); 335,817 left |
| 4 | Remove trips lasting 3 hours or more | From 1.5 to 3 hours, trips are concentrated in the busy afternoon (72% to 84%), as real traffic would be. From 3 hours that share falls to 33%, about the same as for all trips (35%). This fits recording problems but does not prove it | 67 of 335,817 (0.02%); 335,750 left |
| 5 | Remove rows with a negative fare | They are reversals of a charge: 6,936 of the 7,345 sit beside a positive row for the same trip, so keeping both counts one trip twice. Removing the negative row keeps one record of that trip | 7,345 of 335,750 (2.19%); 328,405 left |
| 6 | Remove trips from pickup zones 264 (unknown) and 265 (outside New York City) | Zone 264 gives no pickup area. Times from zone 265 vary more than in any known zone, because one label covers many places, so one answer for it would mean little | 743 of 328,405 (0.23%); 327,662 left |

As a result, the project gives no answer for a trip that starts at JFK. Rule 2 also removes every trip recorded by vendor 7 (Helix), 3,089 of the 3,094. The distance check removes nothing in 9 zones near JFK, or for trips from zones 264 and 265, which have no map outline (rule 6 later removes those two). Because of rule 6, the project gives no answer for a rider starting outside the city. The speed checks may remove some real fast or slow trips. The fare check may remove some real short rides that had a high agreed price.

The fare check is not applied to trips of 1 mile or more. High-fare trips there are quicker than ordinary-fare ones even from the same zone, but the data cannot show whether their records are wrong, and removing those from 1 to 5 miles would drop 71% of them. They are kept, and results will be reported with and without them.

Rule 4 means that rare real delays of 3 hours or more are not reflected. Rule 5 also drops 399 negative-fare rows that had no positive partner, so a few real trips may be lost. Dispute, no-charge and zero-fare trips are kept. How the money ended does not show that the time is wrong: compared with card trips from the same zone, hour and day type, their typical time differs by about 1.4 minutes or less, and most of them are records kept under rule 5.

Flex fare trips are also kept. They look about 7 minutes quicker than card trips overall, but the gap disappears when both are compared within the same vendor, zone, day type and time.

2–4 January 2025 are kept, although they came before congestion pricing began: removing 1–4 January would barely change the yearly figures. Holidays are kept and marked as their own day type: all 11 US federal holidays of 2025, including 1 January. All of them differ from a normal weekday by more than 10 minutes and 7 differ from nearby weekends. They also differ from each other, so one holiday figure can be far from a particular day.

Days around holidays are treated as ordinary days in cleaning and in the baseline table; the model will be tried with a "days from the nearest holiday" input. Ordinary-day times would be too short for the Tuesday before and the Sunday after Thanksgiving 2025.

Trips that cross a clock change are corrected, not removed (rule 0). Autumn trips whose clock duration stays above zero cannot be identified.

LaGuardia pickups are kept as an ordinary pickup area: a rider there really does travel to JFK.

In 12 Queens zones the safe time differs by more than 5 minutes depending on whether the high-fare trips of 1 mile or more are kept. Zone, time, distance and recorded tolls do not explain the difference. Because arriving early costs less than missing a flight, the safe time uses whichever of the two figures is larger, which may be too cautious.

Store-and-forward trips (records held in the taxi and sent later) are kept: compared with trips sent normally from the same vendor, zone, day type and hour, their times differ by 0.2 minutes.
