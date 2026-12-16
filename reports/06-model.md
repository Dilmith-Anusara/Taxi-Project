# Stage 6: model (in progress)

Last updated: 2026-12-16. Decisions and their reasons are in `project-brief.md`.

**Where it stands:** the model in use is CatBoost try 4 with the borough as an extra input (`catboost_try_4_borough`). From September to December 2025 it beats the table baseline and the linear model, and it is slightly worse than the tuned forest (try 4 without the borough: typical error +0.020, pinball +0.008, both ranges above zero; the borough changes the overall scores by 0.001 or less). It was chosen by rules set before the runs. The reason recorded for keeping it over the forest: it is smaller (0.5 MB against 21 to 28 MB) and only slightly worse. No model reaches the 90% target for the safe time (85.2% in September to December). The weak groups remain: Brooklyn and rarely seen zones, and Manhattan weekdays by day in September to December. On the 2026 final test (March to September 2026) it beats the table on typical error and pinball and is slightly better than the tuned forest; its share within the safe time is 87.6%, below the table's 88.6% and the 90% target.

## What the models predict

For a trip to JFK from a pickup zone at a given time:

- the **typical time**: the median duration;
- the **safe time**: the 90th percentile duration.

A linear model is fitted once for each number; a forest gives both from one model. The same two numbers come from the table baseline, so they can be compared directly.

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
| `forest` | Quantile regression forest on the zone's usual time, hour and weekend, settings chosen one at a time | `src/model_forest.py` |
| `forest_tuned` | The same inputs, settings from an Optuna search. The best forest; replaced by the CatBoost model below | `src/model_forest.py`, `src/optuna_forest.py` |
| `catboost_try_4` | CatBoost, one model for both numbers, inputs zone (as a category), the zone's usual time, hour, weekend; settings from an Optuna search (try 4) | `src/optuna_catboost.py`, `src/checks_optuna_catboost_winner.py` |
| `catboost_try_4_borough` | `catboost_try_4` plus the borough as a category. **The model in use** | `src/checks_catboost_borough.py` |

Tools: statsmodels `QuantReg` for the linear models, `quantile-forest` for the forests, CatBoost for the boosted model, Optuna for the searches. Runs are recorded in MLflow; predictions and scores are saved in `data/processed/`.

**Why the logarithm.** Fitted on minutes, the first fold (April) gave 133 typical times of zero or less, mostly for zones next to JFK. On the logarithm an hour changes a trip by a percentage, and predictions stay above zero.

## Linear models: September to December 2025 (106,590 trips, 117 days)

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

## What the linear results show

**Observed**

- `linear` was better than the table in April (typical error -0.51 minutes) and not at the headline.
- `linear_interaction` has a lower typical error than the table in every test month, from -0.66 minutes in February to -0.05 in November.
- No model reaches 90% within the safe time at the headline.

**Reading (not tested)**

- The gain over the table is real in these folds but small: 0.07 minutes is about 4 seconds, and the rider is told to allow about 1.3 minutes less while slightly fewer trips are within the safe time.
- The gain shrinks as the table gets more trips in each cell.
- The shortfall from 90% looks like change from month to month; a table or model fitted on earlier months cannot see it.

## Assumption check: linear models

Share of trips at or below the typical time, September to December (target 50%):

| Time block | `table` | `linear` | `linear_interaction` |
|---|---|---|---|
| weekend 18–20 | 32.6 | 17.7 | 30.0 |
| weekend 21–23 | 49.4 | 29.1 | 46.2 |
| weekday 00–04 | 46.0 | 64.0 | 46.4 |

`linear` assumed one hour pattern for weekdays and weekends. That did not hold. By borough and zone it tracked the table. With the weekend pattern added, all 12 time blocks are within 3.2 points of the table.

## Limits of the linear results

- One year of data; the month is not an input to the linear models.
- `linear_interaction` was chosen after seeing where `linear` failed on the same folds. The 2026 test is not affected by that.
- Many comparisons were made (11 scopes, 4 scores), so a few ranges exclude zero by chance.
- Weather is not used, and no test was run on whether it matters.
- Zones seen only a few times get answers resting on very few trips.

## Quantile regression forest: the method

Confirmed 2026-12-10. A forest is many decision trees, each grown on a random sample of the training trips. This kind keeps trip times in each final box (leaf), so one forest gives both the median and the 90th percentile. An ordinary random forest predicts only the average.

**Run time and size** (exploratory notebook run, 2026-12-13: trained March to July, 146,756 trips; predicted August, 25,406 trips; 100 trees, all trips kept): 15.3 s to fit, 2.7 s to predict, 81.9 MB.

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

**Limits:** April to August only, so not comparable with the September to December headline above; the leaf cap and box size were not yet tuned at this point.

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

**Settings of `forest`, the first forest:** zone as its usual time (k = 0), hour, weekend; 100 trees; smallest box 30; leaf cap 10.

## First forest (`forest`): September to December 2025 (2026-12-14)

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

## Forest: Optuna search over the settings (2026-12-14)

Script `src/optuna_forest.py`. April to August, each month trained on the earlier months from March; 143,222 test trips, 150 days. 100 tries over six settings: smallest box (5 to 200), inputs per question (1 to 3), depth (4 to 20 or no limit), leaf cap (5 to 300), trees (50 to 300), target in minutes or as a logarithm.

**Pass test:** pinball better than `forest` by more than 0.01 and typical error not worse by more than 0.01, both over the whole 95% range. The smallest model that passes wins.

**Changed after seeing the results:** the test was first applied only to the tries that no other try beat on both scores. That gave try 78 (44.0 MB). It was widened to all tries, because the narrower list drops smaller forests that are beaten by very little. 54 of 100 passed; the smallest is try 30.

| | `forest` | try 30 (`forest_tuned`) |
|---|---|---|
| Smallest box | 30 | 33 |
| Inputs per question | 3 | 2 |
| Depth | no limit | 12 |
| Leaf cap | 10 | 8 |
| Trees | 100 | 130 |
| Target | minutes | logarithm |
| Model size (August forest) | 28.2 MB | 21.0 MB |

Each try minus `forest`, April to August (below zero is better):

| Try | Typical error, minutes | Pinball | Model size |
|---|---|---|---|
| 30 | -0.012 (-0.021 to -0.004) | -0.017 (-0.022 to -0.011) | 21.0 MB |
| 78 | -0.031 (-0.048 to -0.016) | -0.036 (-0.048 to -0.025) | 44.0 MB |

**Observed:** forests of depth 7 or less were clearly worse. The lowest pinball scores mostly used 1 input per question and depth 9 to 11.

**Limits**

- The winner was picked from 100 tries on these months, so its gain here is likely flattering.
- Try 30 only just passes: the top of its pinball range is -0.011. With a margin of 0.015 it would fail.
- The later tries mostly used 1 input per question, so 2 and 3 were explored less.

## Tuned forest: September to December 2025 (2026-12-14)

Scripts `src/checks_optuna_winner.py` and `src/model_forest.py`. 106,590 trips, 117 days. The search did not use these months.

**Safety net, set before looking:** keep `forest` if try 30 is worse than it by more than 0.01 on typical error or pinball, over the whole 95% range.

| Score | `table` | `linear_interaction` | `forest` | `forest_tuned` |
|---|---|---|---|---|
| Typical error, minutes | 8.418 | 8.352 | 8.272 | 8.281 |
| Within the safe time (target 90%) | 86.3% | 85.3% | 85.1% | 85.5% |
| Average safe time, minutes | 64.9 | 63.6 | 63.5 | 63.7 |
| Pinball | 2.350 | 2.295 | 2.293 | 2.274 |

`forest_tuned` minus the other model (below zero means `forest_tuned` is lower):

| Score | minus `table` | minus `linear_interaction` | minus `forest` |
|---|---|---|---|
| Typical error | -0.138 (-0.153 to -0.121) | -0.072 (-0.090 to -0.053) | +0.009 (-0.001 to +0.018) |
| Within the safe time, points | -0.78 (-0.99 to -0.59) | +0.27 (+0.15 to +0.40) | +0.42 (+0.31 to +0.53) |
| Average safe time | -1.23 (-1.27 to -1.19) | +0.03 (+0.00 to +0.06) | +0.13 (+0.11 to +0.15) |
| Pinball | -0.076 (-0.090 to -0.062) | -0.021 (-0.028 to -0.014) | -0.019 (-0.026 to -0.012) |

**Result:** `forest_tuned` passes the safety net and replaces `forest`.

**Observed**

- The pinball gain over `forest` held. The typical-error gain did not.
- Try 78, only reported: against `forest`, typical error +0.047 (+0.028 to +0.067), pinball -0.028 (-0.041 to -0.016).

**Observed by month** (all ten test months)

- Against `table`, typical error and pinball are lower in every month.
- Against `forest`, pinball is lower in every month (the range excludes zero in seven), and more trips are within the safe time in every month. Typical error is mixed: clearly lower in April and July, clearly higher in May and September.
- Within the safe time ranges from 76.4% (May) to 90.9% (July).

## Tuned forest against the linear model

| Months | Trips | Typical error, minutes | Pinball |
|---|---|---|---|
| April to August | 143,222 | +0.001 (-0.013 to +0.015) | +0.006 (-0.001 to +0.012) |
| September to December | 106,590 | -0.072 (-0.090 to -0.053) | -0.021 (-0.028 to -0.014) |

By month, pinball is clearly lower in February, September, November and December, clearly higher in August, and not clearly different in the other five.

**Result:** the tuned forest beats the linear model by a small margin from September to December, and is about level with it from April to August.

**Reading (not tested):** the gains are small: 0.072 minutes is about 4 seconds. No model reaches 90% within the safe time at the headline.

**Limits**

- September to December had already been used to report `forest`, and served as the safety net here. 2026 is the only untouched test.
- With ten months and several scores, a few ranges exclude zero by chance.

## Checks on the tuned forest by group (2026-12-15)

Script `src/checks_forest_groups.py`, on the saved predictions (no new fitting). April to August and September to December are checked separately.

**Weak spot, set before looking:** worse than `table` or `linear_interaction` by more than 0.01 on typical error or pinball, over the whole 95% range, in both periods.

**Time of day** (the baseline's 12 blocks)

- One weak spot: weekend 10-11, where pinball is worse than the linear model's by +0.087 (+0.050 to +0.125) and +0.038 (+0.013 to +0.066).
- Against the table, typical error is lower in every block in both periods, and pinball is never clearly worse.
- Weekday 07-11, 14-17 and 18-19 are clearly short of 90% within the safe time in both periods; the linear model is similar.
- The worst block changes between periods: weekend 10-11 has 79.1% within the safe time in April to August and 91.9% in September to December.

**Borough** (Manhattan, Queens, Brooklyn; the others have under 100 test trips)

No weak spot by the rule. The rule looks only at typical error and pinball, so it did not catch this:

| Brooklyn, `forest_tuned` | April to August (4,460 trips) | September to December (3,806 trips) |
|---|---|---|
| At or below the typical time (target 50%) | 38.7% | 39.7% |
| Minus `table`, points | -14.2 (-16.0 to -12.5) | -8.1 (-9.7 to -6.7) |
| Within the safe time (target 90%) | 84.9% | 85.3% |
| Minus `table`, points | -6.8 (-7.9 to -5.9) | -4.3 (-5.3 to -3.5) |

**Limit: the forest's times for Brooklyn are too short.** About 3% of test trips. Its typical times are 4.1 (April to August) and 2.4 (September to December) minutes shorter than the table's for the same trips; for Manhattan the two almost match.

**Reading (not proven):** the forest sees a zone only through its usual time, so Brooklyn zones share boxes with other zones of similar usual time (about 43% of those training trips are from Manhattan, 13% to 17% from Brooklyn) and take their time-of-day pattern. Telling the forest where the zone is would test this. Not done.

**Rarely seen zones** (under 30 training trips). Added to the rule beforehand: a safe-time flag, set when the forest's share within the safe time is more than 5 points below the table's, over the whole range, in both periods.

| | April to August | September to December |
|---|---|---|
| Test trips from rare zones | 2,089 | 433 |
| Within the safe time, `table` / `linear_interaction` / `forest_tuned` | 91.9% / 80.5% / 83.6% | 86.8% / 81.3% / 75.5% |
| `forest_tuned` minus `table`, points | -8.3 (-9.9 to -6.8) | -11.3 (-14.8 to -8.3) |

Flagged. Pinball for rare zones was also worse than the table's from September to December (+0.645, +0.276 to +1.010) but better from April to August, so it is not a weak spot by the error rule.

**Zone by zone.** 88 zones have at least 100 test trips in each period and are shown alone (97.5% of test trips); the rest are grouped. Across those zones the middle zone has 85.4% (April to August) and 85.9% (September to December) of trips within the safe time; the lowest has 75.7% and 78.2%.

**12 zones are flagged in both periods** (about 5% of test trips):

| Flag | Zones |
|---|---|
| Share within the safe time 10 to 17 points below the table's | Central Harlem, Central Harlem North, Alphabet City, Crown Heights North, East New York |
| Typical error or pinball worse than `linear_interaction` by more than 0.01 | Central Harlem, Alphabet City, West Village, Clinton West, Greenwich Village North and South, Morningside Heights, Woodside |
| Typical error worse than `table` | East Village, West Village |

The largest typical-error gaps are 1.0 minute (Central Harlem, April to August) and 1.8 minutes (Woodside, April to August).

**Reading (not proven):** the flagged zones are the ones where the forest does worse than models that are told the zone. The Brooklyn finding is therefore not Brooklyn-only. Manhattan as a whole looked fine because weak zones were offset by zones where the forest does as well or better. A boosting model should be given the zone itself.

**Limit:** zones were flagged only where they failed in both periods; with 88 zones a few extra flags by chance are still possible.

## Prediction speed (2026-12-15)

Script `src/checks_prediction_speed.py`. Forests fitted on March to November (251,649 trips); 500 single-trip calls for December trips. This computer, nothing else timed.

| | `forest` | `forest_tuned` |
|---|---|---|
| One trip, middle time (95% range) | 5.6 ms (5.58 to 5.62) | 6.8 ms (6.83 to 6.86) |
| One trip, 95th percentile | 6.8 ms | 7.4 ms |
| Same trips in one batch, per trip | 0.024 ms | 0.038 ms |
| Model size | 38.5 MB | 28.0 MB |
| Time to load | 0.019 s | 0.016 s |

**Observed:** a single call costs about 180 times more per trip than a batch, so batch timing would understate it.

**Reading (not tested):** about 150 answers a second from one process. The figures cover only the model call: looking up the zone's usual time, a web server and the network add to it.

## Another bagging method: Extra Trees (2026-12-15)

Script `src/checks_extra_trees.py`. One fit with the tuned forest's settings, April to August, 143,222 trips, 150 days. Extra Trees chooses each split threshold at random, and each tree sees all the training trips.

**Bar, set before looking:** pinball lower than the tuned forest's by more than 0.01 and typical error not higher by more than 0.01, over the whole 95% range.

| Score | `forest_tuned` | Extra Trees | Difference |
|---|---|---|---|
| Typical error, minutes | 7.724 | 7.994 | +0.270 (+0.197 to +0.338) |
| Pinball | 2.154 | 2.265 | +0.112 (+0.076 to +0.147) |
| Within the safe time | 85.6% | 89.7% | +4.1 (+3.7 to +4.5) |
| Average safe time, minutes | 61.8 | 65.5 | +3.7 (+3.5 to +4.0) |
| Model size (August forest) | 21.0 MB | 9.2 MB | |

**Result:** does not clear the bar; it is clearly worse on both errors.

**Reading (not tested):** the share within the safe time is higher only because the safe times are longer, which pinball penalises.

**Limit:** the settings were tuned for the random forest, not for Extra Trees, so this does not show that Extra Trees cannot do better. Other bagging variants were not tried.

## Boosting: CatBoost first look (2026-12-15)

Scripts `src/checks_catboost_first_look.py` and `src/checks_catboost_separate.py`. April to August only, 143,222 trips, 150 days. Inputs: the zone as a category, the pickup hour, weekend. CatBoost's usual starting values (learning rate 0.1, depth 6), not searched. Scored after 100, 200, 400 and 800 trees from one fit. A safe time below the typical time is raised to it (30 of 143,222 trips at 800 trees).

| Trees | One model for both: typical error / pinball | One model each: typical error / pinball |
|---|---|---|
| 100 | 7.939 / 2.178 | 7.938 / 2.179 |
| 200 | 7.891 / 2.169 | 7.882 / 2.169 |
| 400 | 7.856 / 2.165 | 7.850 / 2.167 |
| 800 | 7.840 / 2.167 | 7.833 / 2.166 |

For reference: `forest_tuned` 7.724 / 2.154, `linear_interaction` 7.723 / 2.148, `table` 8.049 / 2.261.

CatBoost with one model for both, minus the other model (below zero = CatBoost is lower):

| | Typical error | Pinball |
|---|---|---|
| minus `forest_tuned`, 400 trees | +0.132 (+0.120 to +0.145) | +0.011 (+0.005 to +0.018) |
| minus `forest_tuned`, 800 trees | +0.116 (+0.104 to +0.128) | +0.014 (+0.007 to +0.020) |
| minus `linear_interaction`, 800 trees | +0.117 (+0.103 to +0.131) | +0.020 (+0.014 to +0.026) |
| minus `table`, 800 trees | -0.209 (-0.239 to -0.180) | -0.093 (-0.108 to -0.079) |

**Observed**

- Typical error keeps improving up to 800 trees. Pinball levels off around 400.
- The share within the safe time falls from 85.7% to 85.2% as trees are added.
- **One model for each quantile** (typical error, separate minus one model): -0.001 at 100 trees, -0.009 (-0.012 to -0.006) at 200, -0.005 at 400, -0.007 (-0.010 to -0.004) at 800. The bar was a drop of more than 0.01 over the whole range; no tree count reaches it. Pinball differs by at most 0.002.
- Separate models are still worse than `forest_tuned` at 800 trees: typical error +0.109 (+0.097 to +0.121), pinball +0.012 (+0.006 to +0.018).

**Result:** this CatBoost is better than the table and worse than the tuned forest and the linear model. Splitting the two quantiles into separate models does not close the gap.

**Reading (not tested):** the forest's settings came from a 100-try search and CatBoost has had none. The search below tests this.

### CatBoost and the weak zones

Script `src/checks_catboost_groups.py`, on saved answers, April to August only (CatBoost was not run on September to December). Version: one model per quantile, 800 trees, chosen before looking. The forest's flag rules, applied over this one period to both models. Question set beforehand: of the zones flagged for the tuned forest, how many are no longer flagged for CatBoost, and which zones are newly flagged?

| Group (April to August) | Within the safe time: `table` / `forest_tuned` / CatBoost | At or below the typical time: `table` / `forest_tuned` / CatBoost |
|---|---|---|
| Brooklyn (4,460 trips) | 91.7 / 84.9 / 83.1 | 52.9 / 38.7 / 41.1 |
| Rare zones (2,089 trips) | 91.9 / 83.6 / 86.4 | 58.4 / 41.7 / 50.8 |
| Manhattan, Queens | CatBoost within 0.3 points of the forest | |

CatBoost minus `forest_tuned`: Brooklyn within the safe time -1.8 points (-2.6 to -1.0); rare zones within the safe time +2.8 (+1.4 to +4.2) and typical share +9.1 (+6.7 to +11.2).

**Observed**

- Of the 12 zones flagged for the forest in both periods, 4 are no longer flagged for CatBoost and 8 still are. CatBoost's typical error is lower in 9 of the 12; two Brooklyn zones, Crown Heights North and East New York, are worse.
- In April to August alone, 42 zones are flagged for the forest and 39 for CatBoost: 15 are no longer flagged and 12 are newly flagged (mostly Queens and Brooklyn zones).

**Result:** the zone as a category helps rarely seen zones and some Manhattan zones. It does not fix Brooklyn, and it flags new zones.

**Reading (not tested):** category handling pulls small zones toward the average, which helps the rarest zones and may hurt mid-sized zones whose true times are far from average.

**Limits:** one period only, so these flags are weaker evidence than the forest's two-period flags; no errors were computed for the rare-zone group in this check.

## CatBoost: Optuna search (2026-12-15 and 2026-12-16)

Script `src/optuna_catboost.py`. April to August only (143,222 trips, 150 days); September to December was not used. 100 tries. Searched: inputs (the zone alone, or the zone with its usual time), depth 4 to 8, learning rate 0.03 to 0.3, trees 200 to 1,000, regularisation 1 to 30, target in minutes or as a logarithm. One model gives both numbers. The first try is the first look's settings.

Rule, set before the search: a try beats the tuned forest only if its pinball is lower by more than 0.01 and its typical error is not higher by more than 0.01, both over the whole 95% range; the smallest model among those wins; none passing means the forest stays. The winner then gets the September to December safety net. The search was stopped and restarted several times; two stopped tries are not counted, so the numbering reaches 102.

| | Typical error | Pinball | Size |
|---|---|---|---|
| `forest_tuned` (to beat) | 7.724 | 2.154 | |
| try 1 (the first look's settings) | 7.840 | 2.167 | 2.4 MB |
| **try 4** (the winner) | 7.678 | 2.137 | 0.5 MB |
| try 94 (lowest pinball) | 7.662 | 2.135 | 0.9 MB |

Try 4 minus `forest_tuned`: typical error -0.046 (upper end of the range -0.033), pinball -0.016 (upper end -0.010). Try 94: -0.062 (upper end -0.050) and -0.019 (upper end -0.013). Try 4 settings: zone and usual time as inputs, depth 4, learning rate 0.047, 850 trees, regularisation 26.9, logarithm target.

**Observed**

- 45 of 100 tries pass the rule.
- 16 tries used the zone alone: typical error 7.834 to 7.886, pinball 2.160 to 2.188; none passes. The other 84 used the usual time too: typical error 7.656 to 7.770, pinball 2.135 to 2.161.
- Scores levelled off from about try 20; most later tries are close to try 94's.
- Try 4 wins as the smallest model that passes, and it passes the pinball bar only just (upper end -0.010 against a bar of -0.010). The eight tries with the lowest pinball clear it by 0.002 to 0.003 more.
- Many good tries use a regularisation near the upper limit of the search (30). Pinball is flat across about 7 to 29.

**Reading (not tested):** the zone's usual time is the strongest input again; the zone as a category alone did not close the gap. The winner is the best of 100 on the months it was scored on, so its April to August scores are somewhat optimistic.

## CatBoost try 4: September to December 2025 and the safety net (2026-12-16)

Script `src/checks_optuna_catboost_winner.py`. 106,590 trips, 117 days. The same folds as the other models. Safety net, set before looking: try 4 is dropped only if it is worse than the tuned forest by more than 0.01 on typical error or pinball, over the whole 95% range. Try 94 was run alongside for information only; the decision of 2026-12-16 is that it is not used to choose.

| Model | Typical error | Pinball | Within the safe time (%) | Average safe time (min) |
|---|---|---|---|---|
| `table` | 8.418 | 2.350 | 86.3 | 64.9 |
| `linear_interaction` | 8.352 | 2.295 | 85.3 | 63.6 |
| `forest_tuned` | 8.281 | 2.274 | 85.5 | 63.7 |
| try 4 | 8.301 | 2.282 | 85.2 | 63.5 |
| try 94 | 8.276 | 2.276 | 85.2 | 63.5 |

| Difference (95% range) | Typical error | Pinball |
|---|---|---|
| try 4 minus `forest_tuned` | +0.020 (+0.007 to +0.031) | +0.008 (+0.002 to +0.014) |
| try 4 minus `table` | -0.118 (-0.135 to -0.100) | -0.068 (-0.082 to -0.052) |
| try 4 minus `linear_interaction` | -0.052 (-0.065 to -0.039) | -0.012 (-0.018 to -0.007) |
| try 94 minus `forest_tuned` | -0.005 (-0.016 to +0.005) | +0.002 (-0.003 to +0.007) |

Try 4 minus `forest_tuned`, share within the safe time: -0.28 points (-0.40 to -0.16). No safe time had to be raised to the typical time. The December models are 0.52 MB (try 4) and 1.05 MB (try 94).

**Observed**

- The April to August gain did not hold: try 4 is slightly worse than the tuned forest on both scores in September to December, and both ranges are above zero.
- Try 4 is still better than the table and than the linear model.
- Try 94 is level with the tuned forest.

**Result:** the safety net passes, because the low ends of the ranges (0.007 and 0.002) are below the margin of 0.01. By the rule as written, try 4 replaces the tuned forest. The net only guards against clearly worse; it does not test for better.

**Reading (not tested):** part of try 4's April to August gain was selection luck.

## Checks on try 4 by group (2026-12-16)

Scripts `src/checks_catboost_try4_apr_aug.py` (fits try 4 again on April to August; its scores match the search's to six decimals) and `src/checks_catboost_try4_groups.py`. The same groups and rules as for the tuned forest, in both periods. Where the table, linear and tuned forest numbers appear they match the earlier forest check exactly. April to August were the search months, so try 4 looks better there than it should. About 90 groups are tested, so some flags can arise by chance; a flag needs both periods.

**Observed**

- By the error rule (worse than the table or linear model by more than 0.01 over the whole range, in both periods): none in time of day, borough or the rare-zone group. Two zones: Upper West Side North (pinball worse than linear, +0.043 and +0.035) and Flushing Meadows-Corona Park (typical error worse than linear, +0.482 and +0.194).
- By the safe-time flag (share within the safe time more than 5 points below the table's, in both periods): six zones (Crown Heights North, East New York, Central Harlem, East Harlem North, Stuy Town/Peter Cooper Village, Briarwood/Jamaica Hills), 8 to 17 points below, and the rare-zone group (10.6 and 9.9 points). The tuned forest had 12 flagged zones; which of the two sets overlap was not compared.
- Weekend 10 to 11, the tuned forest's weak spot: try 4 minus `forest_tuned`, pinball -0.066 (-0.105 to -0.027) in April to August and -0.045 (-0.063 to -0.025) in September to December.
- In time of day, borough and the rare-zone group, no group is worse than the tuned forest over the whole range in both periods. This was not computed zone by zone.

| | Within the safe time (%): `table` / `forest_tuned` / try 4 | At or below the typical time (%): `table` / `forest_tuned` / try 4 |
|---|---|---|
| Brooklyn, April to August (4,460 trips) | 91.7 / 84.9 / 85.2 | 52.9 / 38.7 / 42.8 |
| Brooklyn, September to December (3,806) | 89.6 / 85.3 / 85.3 | 47.8 / 39.7 / 41.9 |
| Rare zones, April to August (2,089) | 91.9 / 83.6 / 81.3 | 58.4 / 41.7 / 43.5 |
| Rare zones, September to December (433) | 86.8 / 75.5 / 76.9 | 51.0 / 42.3 / 43.0 |

In Brooklyn, try 4's typical times are higher than the forest's by 0.94 minutes (0.84 to 1.04) in April to August and 0.51 (0.44 to 0.58) in September to December. Try 4 minus the forest in Brooklyn, pinball: -0.070 (-0.097 to -0.047) and -0.023 (-0.052 to +0.008).

In September to December, try 4 is worse than the tuned forest in weekday 07 to 11 (typical error +0.113, +0.087 to +0.139; pinball +0.044, +0.030 to +0.059) and in Manhattan overall (typical error +0.022, pinball +0.013). Weekday 07 to 11 holds 15.5% of the trips, so it accounts for about 0.018 of the overall +0.020 typical-error gap. In that block every model has only 35 to 36% of trips at or below its typical time (target 50%).

**Reading (not tested):** the weak groups are mostly the same as the forest's. The search scored only the overall errors, so it could not see group trade-offs: the first CatBoost look (zone alone) reached 86.4% within the safe time on rare zones in April to August, and try 4 reaches 81.3%. The weekday daytime loss in September to December looks like drift away from the training months that all models share.

## Borough as an input (2026-12-16)

Script `src/checks_catboost_borough.py`. One fit, not a search: try 4's settings plus the borough as a category, for every test month of both periods. Bar, set before running; it passes only if, in both periods, (1) Brooklyn's share within the safe time is higher than try 4's over the whole 95% range, and (2) overall typical error and pinball are not higher than try 4's by more than 0.01 over the whole range. Rare zones are reported but are not part of the bar. Groups under 100 test trips are left out.

Borough version minus try 4 (95% range):

| | April to August | September to December |
|---|---|---|
| Brooklyn, within the safe time (points) | +2.42 (+1.71 to +3.23) | +0.71 (+0.28 to +1.20) |
| Brooklyn, pinball | -0.056 (-0.080 to -0.035) | -0.016 (-0.042 to +0.007) |
| Brooklyn, average safe time (minutes) | 47.9 to 48.5 | 50.0 to 50.2 |
| Queens, within the safe time (points) | -0.43 (-0.62 to -0.27) | -0.42 (-0.57 to -0.26) |
| Queens, pinball | +0.007 (+0.001 to +0.014) | +0.008 (+0.003 to +0.014) |
| Rare zones, within the safe time (points) | +1.25 (+0.32 to +2.16) | +0.69 (-1.16 to +2.42) |
| Rare zones, pinball | -0.068 (-0.101 to -0.038) | -0.148 (-0.289 to -0.022) |
| Overall typical error | -0.005 (-0.008 to -0.001) | 0.000 (-0.003 to +0.003) |
| Overall pinball | -0.002 (-0.003 to 0.000) | -0.001 (-0.002 to +0.001) |

Manhattan and the other zones are unchanged. Brooklyn's share within the safe time is 87.6% (April to August) and 86.0% (September to December) with the borough, against a target of 90%.

**Result:** the bar is met in both periods. By the rule set beforehand, the borough version replaces try 4.

**Limits:** the gain in Brooklyn is small in September to December. Queens pays a small price that the bar did not cover. The overall September to December gap to the tuned forest is not touched.

## The model in use

`catboost_try_4_borough`: one CatBoost model for both numbers (MultiQuantile, 50% and 90%), target as the logarithm of the duration. Inputs: the pickup zone and its borough (categories), the zone's usual time (median of its training trips), the pickup hour, weekend. Depth 4, learning rate 0.0473, 850 trees, regularisation 26.9. A safe time below the typical time is raised to the typical time. September to December 2025: typical error 8.301, pinball 2.282, 85.2% within the safe time (the borough version's overall scores differ from try 4's by 0.001 or less).

## The 2026 final test (2026-12-16)

Script `src/final_test_2026.py`, run once, after `python src/clean.py 2026`. No search and no new settings: the settings are those found on 2025 (try 4 and the tuned forest). Nothing was changed after seeing the results (decision D3 in `project-brief.md`). Before the run the code was rehearsed on 2025 (train March to August, test September): the answers of the table, the tuned forest and `cat_1` matched the saved ones exactly.

**What was tested.** Five models on the same non-holiday 2026 trips: `table` (built from 2025, January-February table for January and February, March-December table for the rest), `forest_tuned` and `cat_1` (both trained on March to December 2025), `cat_2` (the same CatBoost trained on all of 2025, no month) and `cat_3` (`cat_2` with the month as a category). `cat_1` is the model in use; `cat_2` and `cat_3` are reported, not used to switch models. Training trips: 278,771 (March to December), 318,362 (all of 2025). Test trips: 203,492; 16 from 10 zones with no training trip were left out, 203,476 used. No safe time had to be raised to the typical time.

**2026 data.** After the same cleaning rules, 2026 has fewer trips than 2025 (January to September: 286,334 read, 209,447 kept, against 340,727 and 244,788: -16.0% and -14.4%), more high-fare trips of 1 mile or more (8.4% of kept trips, against 6.2%), and the rules for distance, speed and tiny trips removed more per 1,000 trips (distance 22.4 against 14.2) while the negative-fare rule removed fewer (4.3 against 17.1). The reasons are unknown.

### Headline: March to September 2026 (170,085 trips, 209 days)

| Model | Typical error | Pinball | Within the safe time (%) | Average safe time (min) |
|---|---|---|---|---|
| `table` | 8.063 (7.750 to 8.388) | 2.251 (2.159 to 2.355) | 88.6 (87.0 to 90.0) | 64.6 |
| `forest_tuned` | 7.949 (7.639 to 8.270) | 2.175 (2.075 to 2.286) | 87.5 (85.9 to 89.1) | 63.3 |
| `cat_1` (in use) | 7.927 (7.611 to 8.254) | 2.165 (2.063 to 2.276) | 87.6 (85.9 to 89.2) | 63.2 |
| `cat_2` | 8.012 | 2.185 | 86.5 | 62.5 |
| `cat_3` | 7.882 | 2.234 | 85.0 | 61.8 |

Differences from the same days (95% range from redrawing whole days; below zero = the first is lower):

| | Typical error | Pinball | Within the safe time (points) |
|---|---|---|---|
| `cat_1` minus `table` | -0.136 (-0.148 to -0.123) | -0.087 (-0.099 to -0.073) | -1.00 (-1.18 to -0.84) |
| `cat_1` minus `forest_tuned` | -0.022 (-0.031 to -0.014) | -0.010 (-0.013 to -0.007) | +0.03 (-0.05 to +0.10) |
| `cat_2` minus `cat_1` | +0.085 (+0.031 to +0.140) | +0.020 (+0.008 to +0.033) | -1.07 (-1.18 to -0.96) |
| `cat_3` minus `cat_2` | -0.130 (-0.252 to -0.007) | +0.049 (-0.009 to +0.110) | -1.48 (-2.33 to -0.71) |

**Observed**

- `cat_1` is better than the table on typical error and pinball, and its share within the safe time is lower (the table's safe times are 1.4 minutes longer on average).
- `cat_1` is slightly better than the tuned forest on typical error and pinball (about 0.3% and 0.5%); the share within the safe time is the same. In September to December 2025 the order was the other way round.
- Training on all of 2025 (`cat_2`) is worse than March to December (`cat_1`) on typical error, pinball and the share within the safe time.
- The month input (`cat_3`): typical error slightly lower, pinball not different (the range includes zero), safe times shorter and fewer trips within them. The rule set before the run (the pinball range must lie entirely below zero) is not met.
- By month, `cat_1` minus `forest_tuned` on pinball is below zero in all nine months; the range excludes zero in six (January, March, June, July, August, September), touches it in May and includes it in February and April. `cat_1` is lower than the table on typical error in all nine months (the range excludes zero from February to September).
- `cat_3` minus `cat_2` on pinball, by month (single figures, no ranges): January +0.29, February +0.64, March +0.19, April +0.53, May -0.27, June -0.01, July -0.06, August -0.06, September +0.06.
- `cat_1`'s share within the safe time by month: January 93.9%, February 89.0%, March 90.2%, April 83.3%, May 77.4%, June 84.4%, July 94.0%, August 93.1%, September 91.7%.

### January and February 2026 (33,391 trips, 56 days; the March-December models have not seen these months)

| Model | Typical error | Pinball | Within the safe time (%) |
|---|---|---|---|
| `table` (January-February table of 2025) | 9.073 (8.251 to 9.948) | 2.724 (2.420 to 3.079) | 77.9 (74.1 to 81.4) |
| `forest_tuned` | 8.164 | 2.146 | 91.6 (89.7 to 93.5) |
| `cat_1` | 8.165 | 2.139 | 91.5 (89.7 to 93.3) |
| `cat_2` | 7.987 | 2.127 | 90.8 |
| `cat_3` | 8.469 | 2.586 | 75.3 (71.6 to 78.8) |

`cat_1` minus `table`: pinball -0.584 (-0.902 to -0.292), within the safe time +13.7 points (+11.7 to +16.0). `cat_3` minus `cat_2`: pinball +0.458 (+0.199 to +0.749), within the safe time -15.5 points (-17.7 to -13.6).

### Headline by pickup borough

| Borough (trips) | Within the safe time (%): `table` / `forest_tuned` / `cat_1` | `cat_1` minus `table`: typical error / pinball | `cat_1` minus `forest_tuned`: typical error / pinball |
|---|---|---|---|
| Brooklyn (6,956) | 91.5 / 89.3 / 90.3 | -1.101 / -0.223 | -0.130 (-0.184 to -0.073) / -0.021 (-0.041 to -0.003) |
| Manhattan (139,177) | 87.8 / 87.3 / 87.3 | -0.016 / -0.041 | -0.022 (-0.032 to -0.014) / -0.008 (-0.012 to -0.005) |
| Queens (23,693) | 92.1 / 88.5 / 88.3 | -0.561 / -0.319 | +0.006 (-0.014 to +0.027) / -0.016 (-0.024 to -0.007) |

The remaining boroughs together (259 trips, 135 days) are too few to read much into.

**Reading (not tested)**

- The model's advantage over the table is largest in Brooklyn and Queens, where zones have fewer trips and the table falls back to coarser figures; in Manhattan it is small. The model shares what it learns across similar zones.
- `cat_1` over the forest is a toss-up at this precision: the gap is small and the order changed between the two test periods.
- The January and February pattern of 2025 did not repeat in 2026. The table built from those two months fell short (77.9% within the safe time), and so did the month input, while the March to December models did better without having seen them. One year of data cannot separate a month from a one-off, and this fits that.
- Training on all of 2025 pulls the times down because two quick months are mixed in; the models have no way to know the month.
- A model trained on 2025 does not follow month-to-month shifts: the share within the safe time moves between 77% and 94% across months. That is a reason for the monitor stage, not for more modelling.
- Brooklyn's safe-time shortfall of 2025 did not appear in 2026 (90.3%). Groups differ between years.

**Result:** `cat_1` stays the model in use. It beats the baseline table on typical error in every month from February to September, and on pinball in all nine months (the range excludes zero in seven); it is level with or slightly better than the tuned forest; it does not reach the 90% target for the safe time (87.6%, range 85.9 to 89.2). Only the table's range reaches 90% (88.6%, range 87.0 to 90.0), with longer safe times.

## Limits and what is not done

- September to December has been looked at several times for this model (safety net, group checks, borough test), so its scores are not an untouched test. 2026 was the untouched test and was run once (next section).
- The group checks were run for try 4. For the borough version only the borough, rare-zone and overall results exist; the zone flags and the time-of-day results were not run again.
- Prediction speed was not timed for CatBoost (the tuned forest took 6.8 ms for one trip).
- Brooklyn (86.0% within the safe time in September to December), the rare zones (77.6% on 433 trips) and the eight flagged zones remain under the 90% target. No model reaches 90% (open decision 15 in `project-brief.md`).
- Manhattan weekday daytime in September to December is slightly worse than with the tuned forest.
- The searches scored only overall typical error and pinball; group trade-offs were seen afterwards.
- Not tried: XGBoost (decision 2026-12-16), other boosting libraries, other bagging variants beyond Extra Trees, weather, and the month as an input (kept out of the 2025 folds).
- 2026 final test: the January and February months are not like for like for the March-December models; the 2026 data has fewer trips and a different mix (more high-fare trips) than 2025; the share within the safe time varies a lot from month to month (77% to 94%) and the model cannot see that.
- The final test used each 2026 month once and no setting was changed after it. It is also the only test on data the searches never touched, so it should not be repeated with changes.
