# Stage 6: model (in progress)

Last updated: 2026-12-15. Decisions and their reasons are in `project-brief.md`.

**Where it stands:** the forest in use is `forest_tuned`. From September to December it beats the table baseline and, by a small margin, the linear models. From April to August it is about level with the best linear model. No model reaches the 90% target for the safe time. The forest is weakest in 12 zones and in rarely seen zones, which it cannot tell from zones with a similar usual time. One trip takes about 7 ms. Boosting has not been fitted.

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
| `forest_tuned` | The same inputs, settings from an Optuna search. **The forest in use** | `src/model_forest.py`, `src/optuna_forest.py` |

Tools: statsmodels `QuantReg` for the linear models, `quantile-forest` for the forests, Optuna for the search. Runs are recorded in MLflow; predictions and scores are saved in `data/processed/`.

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

## Still to check

- Boosting, given the zone itself as an input, and then which model to carry forward.
- The safe time falling short of 90% (open decision 15 in `project-brief.md`).
