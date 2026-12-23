# Predicting a safe taxi time to JFK

Data: New York City yellow taxi trips, January 2025 to September 2026. For the short version, see the [one-page summary](summary.md).

## The answer first

A model trained on 2025 trips predicts two times for a taxi ride to JFK: a **typical time** (half of trips are quicker) and a **safe time** (meant to cover 9 trips in 10).

On 170,085 trips from March to September 2026, which it had never seen:

- **87.6% of trips finished within the safe time** (95% range 85.9 to 89.2), just short of the 90% target.
- The typical time was off by **7.9 minutes** on average (7.6 to 8.3).
- It was more accurate than a simple table of past trips, but only by 0.14 minutes per trip (0.12 to 0.15). The gain is about 1.1 minutes in Brooklyn, 0.6 in Queens and close to zero in Manhattan.
- The share within the safe time moved between 77% and 94% from month to month. This is the main weakness, and the reason the project includes monthly monitoring.

**Recommendation.** Plan by the safe time, not the typical one: for a weekday afternoon pickup in Manhattan that means about 90 minutes instead of 70 (90 minutes covered 88.3% of 26,175 real trips, range 85.9 to 90.4). For a product, use the model where trips are few, keep the simple table as a fallback in Manhattan, and check the safe time every month.

## The question

From each pickup area, at each time of day, how long does a yellow taxi usually take to reach JFK, and how much longer should a rider allow to arrive on time nine times out of ten?

An average hides the bad trips, and those are the ones that make someone miss a flight. The gap between the two times is called the **buffer**.

## Data and cleaning

The source is the public trip record from the NYC Taxi and Limousine Commission. Trips that end at JFK were kept, then cleaned with a fixed list of rules.

| Year | Trips to JFK read | Kept after cleaning |
|---|---|---|
| 2025 (January to December) | 457,400 | 327,662 |
| 2026 (January to September) | 286,334 | 209,447 |

Most of the removed trips both start and end at JFK (108,208 in 2025), so they are not journeys to the airport. The other rules remove records that cannot be right, for example:

- a distance shorter than the straight line from the pickup zone to JFK, measured on the official zone map;
- an average speed of 60 mph or more, or below 5 mph;
- rows with a negative fare, most of which repeat a trip that is already there.

Trips that cross a clock change are corrected by one hour, not removed. Every rule, its reason and its row count is in the [README](../README.md#cleaning-rules). The rules were set on 2025 and applied to 2026 without changes.

## Method

**Only what is known before the trip.** The model uses the pickup zone, its borough, the zone's usual time, the hour, and weekday or weekend. Distance, fare and dropoff time are only known afterwards, so they are not used.

**A simple baseline first.** The baseline is a table of past trips by zone, day type and time of day. Every model had to be compared with it on the same trips.

**Split by time, never at random.** Models were compared on later months of 2025 after training on earlier ones. 2026 was kept aside and used once, for the final test. No setting was changed afterwards.

**Ranges by whole days.** Trips on the same day share the same traffic, so they are not independent. All ranges come from redrawing whole days, not single trips.

**Four kinds of model.** Scores for September to December 2025 (106,590 trips, 117 days):

| Model | Average error, minutes | Within the safe time | Pinball loss |
|---|---|---|---|
| Table of past trips (baseline) | 8.42 | 86.3% | 2.350 |
| Linear quantile regression | 8.35 | 85.3% | 2.295 |
| Quantile regression forest, tuned | 8.28 | 85.5% | 2.274 |
| CatBoost, tuned (chosen) | 8.30 | 85.2% | 2.282 |

*Pinball loss scores the safe time: being too short costs nine times as much as being too long. Lower is better.*

CatBoost was chosen although the forest scored slightly better here. The gap was small, and the CatBoost model is far smaller (0.5 MB against 21 to 28 MB). On the 2026 test the order was reversed, again by a small amount. The two are close to equal.

## Results on 2026

### The time of day matters

![Typical and safe taxi time from Manhattan to JFK by pickup hour](../figures/typical-and-safe-time-by-hour.png)

Model answers for Manhattan, averaged over the trips in each group:

| Pickup in Manhattan | Trips (days) | Typical | Safe | Buffer | Really within the safe time |
|---|---|---|---|---|---|
| Weekday 00:00 to 04:59 | 5,875 (149) | 31 min | 39 min | 9 min | 78.5% (74.4 to 82.1) |
| Weekday 05:00 to 09:59 | 23,193 (149) | 47 min | 60 min | 13 min | 87.1% (84.4 to 89.6) |
| Weekday 10:00 to 14:59 | 36,851 (149) | 61 min | 76 min | 15 min | 87.2% (85.1 to 89.3) |
| Weekday 15:00 to 18:59 | 26,175 (149) | 70 min | 88 min | 18 min | 88.9% (86.3 to 91.2) |
| Weekday 19:00 to 23:59 | 6,375 (149) | 45 min | 59 min | 14 min | 87.9% (84.8 to 90.6) |
| Weekend 15:00 to 18:59 | 11,695 (60) | 54 min | 67 min | 13 min | 87.3% (81.6 to 91.9) |

The weekday afternoon has both the longest trips and the largest buffer. The weekday hours before 5:00 are a weak spot: the safe time was too short for about one trip in five.

### The safe time does not hold equally well every month

![Share of trips within the safe time, by month of 2026](../figures/share-within-safe-time-by-month.png)

In April, May and June the whole range is below 90%. The model sees only the zone, the hour and the day type, so it cannot follow a month in which all trips are slower. Traffic, roadworks and weather are possible causes, but none was tested.

Giving the model the month as an input did not fix this. In 2026 it left fewer trips within the safe time (85.0% against 86.5% for the same model without the month). One year of data cannot separate a yearly pattern from a one-off.

### The model helps most where trips are few

![Change in average error against the simple table, by borough](../figures/model-against-table-by-borough.png)

In Manhattan each zone has many trips, so a table already does well. In Brooklyn and Queens many zones have few trips and the table falls back on broader groups. A likely reason for the model's gain there is that it shares what it learns between similar zones; this was not tested.

The table is not worse on everything. Its safe times are 1.4 minutes longer on average, and 88.6% of trips finish within them.

## From model to service

- **Pipeline.** One command cleans a year of data, builds the baseline and scores it, and stops with a message if a step fails. 75 automated tests cover the main rules and calculations.
- **Repeatable training.** Two fits of the same model gave answers up to 23 minutes apart for some questions, because the work was shared between processor cores in a different order each time. Training on one core made two fits identical on all 11,568 test questions.
- **Checked before use.** Each fitted model is saved in MLflow, loaded again in a fresh process, and compared with its reference answers. Only then is it marked for use.
- **API.** A FastAPI service takes a zone and a pickup time and returns both times. A simple web page asks the questions for people who do not know zone numbers. It refuses, with a clear message, when it has no basis for an answer: holidays, unknown zones and unclear time zones. It is [online](https://jfk-taxi-time.onrender.com) on a free host, so it sleeps when unused and can take a minute or more to wake up.
- **Monitoring.** Each month, one script compares predictions with real trips and gives OK, a warning or an alarm. A second one checks whether the trips still look like the training data. In May 2026 the inputs looked normal while the safe time failed, so both checks are needed.

## Limitations

- The safe time is below its 90% target overall, and far below it in some months.
- The time runs from pickup to dropoff. Waiting for a taxi, check-in and security are not included.
- There is no answer for public holidays, for trips that start at JFK, or for pickups outside the city, apart from Newark Airport.
- Days next to a holiday are treated as ordinary days, so their times may be too short.
- Trips of 3 hours or more were removed as likely recording errors, so rare real delays of that length are missing.
- 2026 has fewer trips than 2025 and a different mix, for unknown reasons.
- The alarm levels were chosen after seeing results from 2025 and 2026. Only months from October 2026 on test them fairly.
- These are patterns in recorded trips. They do not show what causes a delay.

## What could come next

1. Add a signal of current traffic, or of the last few weeks' trip times, so that the safe time can follow a slow month.
2. Correct the weekday hours before 5:00.
3. Retrain with 2026 data included. It would then need new months for a fair test.

## Where the numbers come from

- 2026 results: `src/final_test_2026.py`, run once.
- Figures and the time-of-day table: `src/make_figures.py`, which reads the saved results.
- Model comparison on 2025: [06-model.md](06-model.md).
- Decisions and their reasons: [project-brief.md](../project-brief.md).
