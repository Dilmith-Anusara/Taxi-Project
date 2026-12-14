# Stage 6: model (in progress)

Last updated: 2026-12-10. Decisions and their reasons are in `project-brief.md`.

## What the models predict

For a trip to JFK from a pickup zone at a given time:

- the **typical time**: the median duration;
- the **safe time**: the 90th percentile duration.

Two models are fitted, one for each number. The same two numbers come from the table baseline, so they can be compared directly.

**Inputs allowed:** only what is known when the rider asks. Trip distance, fare, tip and dropoff time are not allowed. So far: pickup zone, pickup hour, day type (weekday or weekend). Holidays are left out.

## How the models are scored

- Rolling monthly folds inside 2025: train on earlier months, test on a later one. Test months: April to December (training from March), and February (training from January).
- Headline: September to December together.
- Test trips from a zone with no training trip are left out and counted (92 of 268,988 over all folds; 8 in the headline months).
- Four scores: typical error (average minutes between the typical time and the real time), share of trips within the safe time (target 90%), average safe time, and pinball loss (0.9 for each minute too short, 0.1 for each minute too long; lower is better).
- 95% ranges for differences come from resampling whole days.
- Every model is compared with the table baseline on the same trips.

## Models so far

| Name | What it is | Script |
|---|---|---|
| `table` | Median and 90th percentile of past trips by zone, day type and time (the baseline) | `src/baseline.py` |
| `linear` | Linear quantile regression on the logarithm of the duration | `src/model_linear.py` |
| `linear_interaction` | `linear` plus a separate hour pattern for weekends | `src/linear_interactions.py` |

Tool: statsmodels `QuantReg`. Runs are recorded in MLflow; predictions and scores are saved in `data/processed/` (`model_linear_*` and `model_linear_interaction_*`).

**Why the logarithm.** Fitted on minutes, the first fold (April) gave 133 typical times of zero or less, mostly for zones next to JFK. On the logarithm an hour changes a trip by a percentage, and predictions stay above zero.

## Results: September to December 2025 (106,590 trips, 117 days)

| Score | `table` | `linear` | `linear_interaction` |
|---|---|---|---|
| Typical error, minutes | 8.42 | 8.68 | 8.35 |
| Within the safe time | 86.3% | 85.4% | 85.3% |
| Average safe time, minutes | 64.9 | 64.1 | 63.6 |
| Pinball | 2.35 | 2.36 | 2.29 |

Differences with 95% ranges (negative means the first-named model is lower):

| Score | `linear` minus `table` | `linear_interaction` minus `table` | `linear_interaction` minus `linear` |
|---|---|---|---|
| Typical error | +0.26 (+0.21 to +0.32) | -0.07 (-0.09 to -0.04) | -0.33 (-0.38 to -0.28) |
| Within the safe time, points | -0.93 (-1.17 to -0.71) | -1.05 (-1.26 to -0.86) | -0.12 (-0.35 to +0.10) |
| Average safe time | -0.80 (-0.90 to -0.69) | -1.26 (-1.31 to -1.22) | -0.46 (-0.58 to -0.36) |
| Pinball | +0.01 (-0.01 to +0.03) | -0.06 (-0.07 to -0.04) | -0.07 (-0.09 to -0.04) |

## What the results show

**Observed**

- `linear` was better than the table in April (typical error -0.51 minutes) and not at the headline.
- `linear_interaction` has a lower typical error than the table in every test month, from -0.66 minutes in February to -0.05 in November.
- No model reaches 90% within the safe time at the headline.

**Reading (not tested)**

- The gain over the table is real in these folds but small: 0.07 minutes is about 4 seconds, and the rider is told to allow about 1.3 minutes less while slightly fewer trips are within the safe time.
- The gain shrinks as the table gets more trips in each cell.
- The shortfall from 90% looks like change from month to month; a table or model fitted on earlier months cannot see it.

## Assumption check

Share of trips at or below the typical time, September to December (target 50%):

| Time block | `table` | `linear` | `linear_interaction` |
|---|---|---|---|
| weekend 18–20 | 32.6 | 17.7 | 30.0 |
| weekend 21–23 | 49.4 | 29.1 | 46.2 |
| weekday 00–04 | 46.0 | 64.0 | 46.4 |

`linear` assumed one hour pattern for weekdays and weekends. That did not hold. By borough and zone it tracked the table. With the weekend pattern added, all 12 time blocks are within 3.2 points of the table.

## Limits

- One year of data; the month is not tried as an input in the 2025 folds.
- `linear_interaction` was chosen after seeing where `linear` failed on the same folds. The 2026 test is not affected by that.
- Many comparisons were made (11 scopes, 4 scores), so a few ranges exclude zero by chance.
- Weather is not used, and no test was run on whether it matters.
- Zones seen only a few times get answers resting on very few trips.

## Next: bagging

**Model (confirmed 2026-12-10).** A quantile regression forest: it keeps the trip times in each leaf, so one forest gives both the median and the 90th percentile. An ordinary random forest predicts only the average.

**To decide before fitting**

1. How the zone is given to the trees.
2. The smallest leaf size (the table needs 100 trips for a 90th percentile).
3. Where settings are chosen. Proposal: on the April to August folds, keeping September to December for the report.
4. A trial for run time and memory. **Done 2026-12-13** (notebook run, exploratory; trained March to July, 146,756 trips, predicted August, 25,406 trips; inputs zone usual time, hour, weekend; smallest box 30, all trips kept): 100 trees took 15.3 s to fit and 2.7 s to predict, and the model is 81.9 MB (10 trees: 1.1 s, 0.4 to 0.5 s, 10.3 MB). About 110 forests (two box sizes, five values of k) would take roughly 33 minutes, without scoring.

**To check after fitting**

1. The four scores with ranges against `table` and `linear_interaction` on the same trips.
2. Shares by time block, borough and zone.
3. Rare zones on their own.
4. Whether the map distance and the days from the nearest holiday help, added one at a time.
5. Model size and prediction speed, needed at the serving stage.
