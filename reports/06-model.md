# Stage 6: model (in progress)

Last updated: 2026-12-14. Decisions and their reasons are in `project-brief.md`.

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
| `forest` | Quantile regression forest on the zone's usual time, hour and weekend (settings below) | `src/model_forest.py` |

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

## Forest: how to give it the zone (2026-12-14)

Script `src/compare_zone_inputs.py`. April to August, each month trained on the earlier months from March; 143,222 test trips, 150 days. Inputs besides the zone: hour and weekend. 100 trees, all trips kept in each leaf, smallest box 30 and 100.

- **C:** the zone's usual (median) time. **D:** the zone's centre point and distance to JFK. **Both:** C and D.
- Rule, fixed beforehand: start with C; replace it only if another input is better by more than 0.01 on both typical error and pinball over the whole 95% range.

Each option minus C (below zero is better):

| Box | Option | Typical error, minutes | Pinball |
|---|---|---|---|
| 30 | D | -0.034 (-0.045 to -0.024) | -0.012 (-0.016 to -0.008) |
| 30 | Both | -0.037 (-0.044 to -0.030) | -0.007 (-0.010 to -0.004) |
| 100 | D | -0.027 (-0.040 to -0.014) | -0.013 (-0.019 to -0.008) |
| 100 | Both | -0.049 (-0.056 to -0.042) | -0.010 (-0.014 to -0.007) |

**Result:** C at both box sizes. D and both are slightly better, but not by the margin on pinball; a margin of 0.007 or lower would have picked D.

**Blending rare zones with their borough** (k = 10, 30, 100, borough only) did not pass for any k, so k = 0.

The forest with C (minus means better than the other model):

| Compared with | Box | Typical error, minutes | Pinball |
|---|---|---|---|
| `table` | 30 | -0.313 (-0.339 to -0.288) | -0.093 (-0.108 to -0.077) |
| `table` | 100 | -0.276 (-0.301 to -0.251) | -0.099 (-0.112 to -0.085) |
| `linear_interaction` | 30 | +0.013 (-0.003 to +0.029) | +0.020 (+0.014 to +0.027) |
| `linear_interaction` | 100 | +0.050 (+0.033 to +0.067) | +0.014 (+0.008 to +0.020) |

**Reading:** the forest beats the table and does not beat the linear model with the weekend pattern. No model reaches 90% within the safe time (85% to 87%).

**Limits:** April to August only, so not comparable with the September to December headline above; the leaf cap and box size are not yet tuned.

## Forest: smallest box size (2026-12-14)

Script `src/tune_box_size.py`. Zone given as its usual time (k = 0), April to August, 143,222 trips, 150 days.

| Smallest box | Typical error, minutes | Pinball | Within the safe time |
|---|---|---|---|
| 10 | 7.734 (7.435 to 8.066) | 2.199 (2.076 to 2.341) | 84.5% |
| 30 | 7.736 (7.437 to 8.067) | 2.168 (2.048 to 2.306) | 85.1% |
| 50 | 7.747 (7.456 to 8.076) | 2.161 (2.044 to 2.299) | 85.3% |
| 100 | 7.773 (7.485 to 8.104) | 2.162 (2.047 to 2.301) | 85.5% |

**Result:** 30 for both numbers. No size beat it by more than 0.01. The box size changes the scores little and does not bring the safe time near 90%.

## Forest: leaf cap (2026-12-14)

The number of trips each tree keeps from a box. Box 30, April to August. Each row is that cap minus keeping all trips (above zero is worse).

| Cap | Typical error, minutes | Pinball | Model size (August forest) |
|---|---|---|---|
| 10 | +0.000 (-0.002 to +0.003) | +0.003 (+0.000 to +0.005) | 28.2 MB |
| 30 | -0.003 (-0.005 to -0.001) | +0.000 (-0.001 to +0.002) | 38.1 MB |
| 100 | -0.001 (-0.002 to +0.000) | +0.000 (-0.000 to +0.001) | 63.6 MB |
| 300 | -0.000 | +0.000 | 77.6 MB |
| keep all | 0 | 0 | 81.9 MB |

**Result:** 10, the smallest tested; all caps were within 0.01 of keeping all. A cap below 10 was not tested.

**Forest settings for the final run:** zone as its usual time (k = 0), hour, weekend; 100 trees; smallest box 30; leaf cap 10.

## Forest: results, September to December 2025 (2026-12-14)

106,590 trips, 117 days, the same trips for all three. No forest setting was chosen on these months.

| Score | `table` | `linear_interaction` | `forest` |
|---|---|---|---|
| Typical error, minutes | 8.418 (8.021 to 8.832) | 8.352 (7.952 to 8.769) | 8.272 (7.875 to 8.689) |
| Within the safe time | 86.3% (84.7 to 87.8) | 85.3% (83.6 to 86.8) | 85.1% (83.4 to 86.7) |
| Average safe time, minutes | 64.9 (63.7 to 66.0) | 63.6 (62.4 to 64.7) | 63.5 (62.3 to 64.6) |
| Pinball | 2.350 (2.215 to 2.517) | 2.295 (2.154 to 2.468) | 2.293 (2.152 to 2.467) |

Forest minus the other model (below zero means the forest is lower):

| Score | minus `table` | minus `linear_interaction` |
|---|---|---|
| Typical error | -0.146 (-0.160 to -0.132) | -0.080 (-0.100 to -0.059) |
| Within the safe time, points | -1.20 (-1.41 to -0.99) | -0.15 (-0.28 to -0.02) |
| Average safe time | -1.36 (-1.40 to -1.32) | -0.10 (-0.13 to -0.06) |
| Pinball | -0.057 (-0.073 to -0.040) | -0.002 (-0.010 to +0.006) |

**Observed by month**

- Against the table, typical error and pinball are lower in every test month (December's pinball range includes zero).
- Against `linear_interaction`, the forest is worse in pinball in April to August except February (April, May, June, July, August: +0.017 to +0.033) and level in September to December. Its typical error is lower in each of September to December (-0.065 to -0.108), and was higher in April (+0.104).

**Reading (not tested):** the forest may need more training trips than the linear model. The gains are small: 0.08 minutes is about 5 seconds. No model reaches 90% within the safe time.

**Limit:** `linear_interaction` was chosen after seeing failures on folds that include September to December; the forest's settings were chosen on April to August.

## Forest: month as an input (2026-12-14)

Script `src/checks_month_input.py`. April to August, 143,222 trips, 150 days. With month minus without:

| Score | Difference |
|---|---|
| Typical error, minutes | +0.043 (-0.080 to +0.159) |
| Pinball | -0.000 (-0.040 to +0.038) |
| Within the safe time, points | +0.81 (+0.32 to +1.32) |
| Average safe time, minutes | +0.78 (+0.52 to +1.08) |

**Result:** not kept. Slightly more trips are within the safe time only because the safe times are longer; pinball, which weighs both, does not change.

**Reading (not tested):** a test month is treated like the latest training month, so the effect follows that month: after May, June gets longer safe times; after July, August gets shorter ones.

## Forest: days from the nearest holiday (2026-12-14)

Script `src/checks_holiday_input.py`. June to December. Input: -3 to -1 days before a holiday, +1 to +3 after, otherwise "far". With the input minus without (above zero is worse for typical error and pinball):

| Score | Near holidays (38,197 trips, 45 days) | All trips (186,114 trips, 207 days) |
|---|---|---|
| Typical error, minutes | +0.277 (+0.048 to +0.525) | +0.045 (-0.003 to +0.102) |
| Pinball | +0.159 (+0.059 to +0.297) | +0.032 (+0.009 to +0.063) |
| Within the safe time, points | -3.6 (-6.0 to -1.5) | -0.6 (-1.2 to -0.2) |
| Average safe time, minutes | -1.25 (-2.17 to -0.41) | -0.19 (-0.40 to +0.00) |

**Result:** not kept.

**Reading (not tested):** the forest learns "near a holiday" from a few holidays, mostly in summer, and applies it to other holidays that behave differently. It shortened safe times near holidays, and fewer trips fitted within them.

**Limit:** one year, at most seven holidays to learn from. It does not show that holidays have no effect.
