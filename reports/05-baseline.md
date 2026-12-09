# Stage 5: The baseline table

**Status:** the baseline decisions are made, the table (`src/summary.py`) and its scoring (`src/score_baseline.py`) are built and run on 2025. The project owner has not yet checked this report. The final test on 2026 is not run.
**Last updated:** 2026-12-02

*Draft written by Claude from the project record. The project owner has not yet checked it. Decisions are the owner's. Lines marked "Reading" are Claude's interpretation, not proven facts.*

## Goal of this stage

The baseline is the simplest possible answer to the project question: for a pickup area, a day type and a time of day, the typical time (median) and the safe time (90th percentile) of the cleaned 2025 trips. Every model built later has to beat it, using the same test data.

## What a row of the table is

One row is one group of trips (not one trip). A group is a pickup area, a day type (weekday, weekend or holiday) and a time block of the day. The columns proposed so far, not yet decided: the group, the number of trips, the median, the 90th percentile, the buffer (safe minus typical), an interval for the safe time, and a flag for whether a fallback was used.

## Data used

The cleaned 2025 trips (`data/processed/trips_2025.parquet`, 327,662 trips). The checks below leave out the 9,300 holiday trips, because what the table answers on a holiday is still open. The 2026 data is not used (decision D3).

## Check 1: does each month have the hourly pattern of May?

**Question.** The draft time blocks were chosen from May. Does the hourly pattern hold in other months?

**Rule (set 2026-11-25).** A gap of more than 10 minutes counts as different. A group needs 30 trips for the median and 50 trips for the safe time.

| | Groups compared | Outside May's pattern |
|---|---|---|
| Typical time, against May | 467 | 27 (all faster than May) |
| Typical time, against the middle month | 516 | 5 |
| Safe time, against May | 445 | 60 (53 faster, 7 slower) |
| Safe time, against the middle month | 487 | 35 |

Outside May's pattern, by month (typical time, safe time): January 13 of 41 and 17 of 39; February 9 of 40 and 15 of 38; March 0 and 7 of 41; April 0 and 5 of 41; July 2 of 44 and 5 of 42; August 3 of 44 and 3 of 41; every other month 0 to 3.

**Reading.** The earlier exploration found 25 of 476 and 63 of 451, so the result is the same. Apart from January and February, which are faster, every month has May's hourly pattern for the typical time. The safe time is noisier.

## Check 2: do the hours inside each draft block behave alike?

**Question.** The cut points between blocks were never tested with numbers. Within a block, do the hourly figures stay within 10 minutes of each other?

| | Month-blocks examined | Hours differ by more than 10 minutes |
|---|---|---|
| Typical time | 141 | 13 (9%) |
| Safe time | 140 | 34 (24%) |

Months (out of 12) in which the hours of a block differ by more than 10 minutes, typical time and safe time: weekday 18–19: 5 and 9; weekday 20–23: 1 and 7; weekday 07–11: 2 and 5; weekend 00–09: 0 and 5; weekend 12–17: 3 and 5; weekend 18–20: 2 and 2. Five blocks never exceed it (weekday 00–04, 12–13 and 14–17; weekend 10–11 and 21–23), except weekday 05–06 once for the safe time.

**Reading.** The cut points work well for the typical time and less well for the safe time. The weakest blocks are weekday 18–19 and 20–23, and weekend 00–09 and 12–17. A safe time from about 50 trips per hour is noisy, and this check cannot separate noise from a real difference. 89 of the 576 month-hour groups have fewer than 50 trips, so night-time blocks are mostly untested one month at a time.

## Check 3: the table by hour or by block

**Question.** Is a table by pickup zone, day type and hour (with the block as fallback, layout C) better than one by zone, day type and block (layout A)?

**Method.** Both were built from January to September 2025 (238,285 trips) and tested on October to December 2025 (80,077 trips, 88 days). This is a temporary split to compare layouts, not the decision on how to split the data. Ranges are 95% ranges from resampling whole days 2,000 times.

| | Minimum group size 30 | | | Minimum group size 100 | | |
|---|---|---|---|---|---|---|
| | A | C | C minus A | A | C | C minus A |
| Typical time, average error (minutes) | 9.01 | 8.83 | −0.18 (−0.22 to −0.15) | 9.17 | 9.02 | −0.14 (−0.17 to −0.11) |
| Safe time, share of trips within it (target 90%) | 82.5 | 81.8 | −0.70 (−0.91 to −0.50) | 82.7 | 82.5 | −0.23 (−0.37 to −0.09) |
| Safe time, pinball loss (lower is better) | 2.44 | 2.45 | +0.01 (−0.00 to +0.03) | 2.46 | 2.45 | −0.01 (−0.02 to +0.00) |

Layout C uses the hour for 87.3% of the test trips at group size 30, and 64.7% at group size 100. It has 6,004 zone-by-hour groups against 2,021 zone-by-block groups in A.

**Reading.** C is slightly better for the typical time, by about 0.15 minute on an error of 9 minutes. For the safe time the two are the same. The gain is small for three times as many groups. This check used the whole year; it is repeated on the two-period basis in "Check 6".

## Check 4: how many later trips does the safe time cover?

**Question.** The safe time should cover about 9 trips in 10. Does it, on trips the table was not built from?

| Tested on (layout A, group size 30) | Coverage | Trips | 95% range |
|---|---|---|---|
| January to September, the trips the table was built from | 89.9% | 238,285 | 88.8 to 90.9 |
| October to December (built on January to September) | **82.5%** | 80,077 | 80.2 to 84.8 |
| Same, with the cautious safe time rule | 83.0% | 80,077 | 80.8 to 85.3 |
| Built on March to September (January and February left out) | 84.2% | 80,077 | 82.1 to 86.3 |
| Same, with the cautious rule | 84.7% | 80,077 | 82.6 to 86.8 |

Trip times were slower in October to December: the average duration is 50.7 minutes for January to September and 53.3 for October to December, and the 90th percentile of all trips is 74.0 and 79.1 minutes.

**Month by month** (built on all earlier months, tested on the next one), coverage plain and with the cautious rule: April 84.0% and 84.3%; May 72.1% and 72.4%; June 81.2% and 81.7%; July 88.9% and 89.3%; August 88.6% and 89.0%; September 84.4% and 84.9%; October 83.4% and 83.9%; November 85.6% and 86.2%; December 81.2% and 81.8%.

**Where the shortfall sits** (built on January to September, tested on October to December): zone level 82.3% (76,213 trips), borough fallback 86.1% (3,805), whole city 79.7% (59); Manhattan 81.9% (67,134), Queens 86.2%, Brooklyn 85.0%; weekday 82.3%, weekend 83.0%. The lowest blocks are weekend 18–20 (71.6%), weekday 18–19 (77.4%) and weekday 05–06 (78.7%).

**Reading.**

- The table is honest on the trips it was built from (89.9%) and not on later ones (82.5%).
- The shortfall follows a shift in the level of trip times. In May, the month's 90th percentile was 80.3 minutes against 69.8 in the earlier months, and the coverage was 72.1%. In July and August, the months were quicker than before, and the coverage was 88.6% to 89.3%.
- It is not caused by the layout, the day type or small zones. The cautious rule adds about 0.5 points, and leaving out January and February about 1.7 points. Both together reach 84.7%, still below 90.
- Part of the rest looks like noise from small groups: even the quicker months stay under 90%. This was not measured.
- A table built on 2025 will probably cover less than 90% on 2026 if 2026 is slower. This cannot be checked now (decision D3).

## Decision (2026-12-02): the coverage shortfall moves to the model stage

**Options considered:**

| Option | What | Trade-off |
|---|---|---|
| A. Report it as a limit of a fixed table | State that coverage is about 82% to 85% against 90% | Honest and simple; it gives the model something to beat |
| B. Add a margin | Raise the safe time until a later validation period reaches 90% | Restores the target; the margin is fitted to one validation period |
| C. Use recent months only | Build the table from the latest months | Follows drift; fewer trips per group |
| D. Let the model handle it | Give the model the month as an input | Moves the problem to the next stage |

**Decision: do not take option A now. The question is moved to the model stage**, where it can be decided whether a solution exists or reporting the shortfall as a limit is better. Reason (owner): decide it with the model's results in view. It is recorded as open decision 15 in the brief.

**Condition.** The baseline is built and scored as it is, with its test numbers saved, so a model can be compared with it. No fix is tuned on the 2026 data.

## Check 5: how to treat the month

**Question.** One table for the whole year, two tables (January–February and March–December), or one table for each month?

**What we saw** (318,362 weekday and weekend trips of 2025; a group is a pickup zone, day type and draft block).

| Option | Groups | Groups with 30+ trips | Trips in groups of 30+ | 50+ | 100+ | Middle group size |
|---|---|---|---|---|---|---|
| Whole year pooled | 2,124 | 840 | 97.0% | 95.3% | 91.2% | 15 |
| Two periods | 3,441 | 1,118 | 95.2% | 92.3% | 85.9% | 9 |
| Each month | 15,507 | 2,781 | 74.7% | 62.0% | 38.6% | 5 |

**January–February against March–December** (whole days resampled 1,000 times):

| | Trips (days) | Typical time | Safe time |
|---|---|---|---|
| January–February | 39,591 (56) | 45.9 | 66.1 |
| March–December | 278,771 (298) | 51.4 | 76.4 |
| Difference | | −5.5 (−7.8 to −3.0) | −10.3 (−13.0 to −7.4) |
| Weekdays only | | −5.0 | −11.0 |
| Weekends only | | −7.4 | −12.3 |

In 205 matched groups (zone, day type and block with 50+ trips in each period), January–February is quicker by more than 10 minutes in 44 for the typical time and 109 for the safe time, and slower in none.

**Time-ordered test inside 2025.** The pooled table was built from January to September (238,285 trips), the two-period table from March to September (198,694 trips), and both were tested on October to December (80,077 trips, 88 days).

| | Pooled | Two periods | Two periods minus pooled |
|---|---|---|---|
| Typical time, average error (minutes) | 9.01 | 8.79 | −0.21 (−0.30 to −0.12) |
| Safe time, share within it (target 90%) | 82.5% | 84.2% | +1.73 (+1.53 to +1.93) |
| Safe time, pinball loss | 2.44 | 2.38 | −0.06 (−0.08 to −0.03) |

**Reading.**

- January–February is clearly quicker in 2025, and mixing it into one table costs about 1.7 points of coverage on later months.
- The split rests on 56 days of one year. The cause is unknown: the start of congestion pricing (5 January), the holiday week and the weather were not separated.
- A table for each month has groups that are too small, and it cannot be tested inside 2025, because there is no earlier January to build January's table from.

**Options considered:** the whole year pooled; two periods; each month; a pooled table with the month as a model input later.

**Decision (2026-12-02): two periods, January–February and March–December.** Reason (owner): the data shows it. Each trip is answered from the table of the period its pickup month belongs to, which is known before the trip.

**Limits.**

- The split rests on 56 days of one year, and the boundary was chosen after looking at 2025.
- If January–February 2026 is not quicker, the January–February table will be wrong. That is reported as a limitation and the rule is not changed after seeing 2026 (decision D3).
- The check is in `src/checks_month_handling.py`.

## Check 6: the layout again, on the two-period basis

**Question.** Check 3 built both layouts from January to September. Now that the table is built by period (decision on the month), does the answer change?

**Method.** Both layouts were built from March to September 2025 (198,694 trips) and tested on October to December (80,077 trips, 88 days). Ranges are 95% ranges from resampling whole days, 2,000 times.

| | Group size 30: A | C | C minus A | Group size 100: A | C | C minus A |
|---|---|---|---|---|---|---|
| Typical time, average error (minutes) | 8.79 | 8.63 | −0.17 (−0.20 to −0.13) | 8.98 | 8.85 | −0.12 (−0.15 to −0.09) |
| Safe time, share within it (target 90%) | 84.2 | 83.5 | −0.76 (−0.98 to −0.56) | 84.5 | 84.3 | −0.25 (−0.40 to −0.10) |
| Safe time, pinball loss (lower is better) | 2.38 | 2.40 | +0.01 (−0.00 to +0.03) | 2.40 | 2.40 | −0.00 (−0.01 to +0.01) |

Layout C answers with the hour for 85.5% of the test trips at group size 30 and 59.5% at size 100. For the March to December period alone, the table has 1,974 zone-by-block groups (703 with 30+ trips, 410 with 100+) and 5,815 zone-by-hour groups (1,442 with 30+, 532 with 100+).

**Mixed choice (typical time from the hour table, safe time from the block table).** On the test trips, the typical time was never above the safe time. The smallest buffer (safe minus typical) was 2.8 minutes at group size 30 (1st percentile 5.1, middle 13.5) and 3.5 minutes at group size 100 (5.5 and 13.7).

**Reading.**

- The answer is the same as in Check 3. The hour layout helps the typical time by 0.12 to 0.17 minute (7 to 10 seconds on an error of about 9 minutes). It does not help the safe time, and it covers a little fewer trips.
- Because each result depends on one half of the answer, the typical time and the safe time can be taken from different layouts.
- Which blocks the hour layout helps was not checked.

**Options considered:** the block layout for both numbers; the hour layout for both; the hour layout for the typical time and the block layout for the safe time.

**Decision (2026-12-02): the typical time by zone, day type and hour; the safe time by zone, day type and block.** Reason (owner): it follows the data. Where an hour group has too few trips, the typical time falls back to the block, then the borough, then the whole city; the safe time falls back from the block to the borough, then the whole city.

**Limits.**

- The gain for the typical time is small.
- The layout was chosen on the same test period that shows the gain.
- Two layouts have to be built and explained.
- The buffer check used test trips only. `src/summary.py` should stop with a message if any group has a typical time above its safe time.
- The check is in `src/checks_baseline_layouts.py`.

## Check 7: the minimum group size

**Question.** Currently the minimum is 30 trips for everything. A 90th percentile from 30 trips rests on about three trips. Is a larger minimum better for the safe time?

**Method.** The decided layout was built from March to September 2025 (198,694 trips) and tested on October to December (80,077 trips, 88 days). Ranges are 95% ranges from resampling whole days, 2,000 times. The typical time uses hour groups, then block, borough and city; the safe time uses block groups, then borough and city.

**Accuracy on later trips** (differences against size 30):

| Minimum size | Typical time: average error (minutes) | Safe time: share within it (target 90%) | Safe time: pinball loss | Typical time from an hour group | Safe time from a zone-block group |
|---|---|---|---|---|---|
| 20 | 8.59 (−0.04) | 84.10% (−0.13) | 2.38 | 89.4% | 96.5% |
| 30 | 8.63 | 84.23% | 2.38 | 85.5% | 94.7% |
| 50 | 8.70 (+0.08) | 84.25% (+0.02) | 2.39 | 77.5% | 92.1% |
| 100 | 8.85 (+0.22) | 84.50% (+0.28) | 2.40 (+0.02) | 59.5% | 86.0% |
| 200 | 9.07 (+0.44) | 84.47% (+0.24) | 2.43 (+0.05) | 37.3% | 75.6% |

The ranges of the differences exclude zero for the typical error at every size, and for the pinball loss at sizes 100 and 200. The coverage difference at 100 is +0.28 (+0.20 to +0.37).

**How uncertain a figure is, by group size** (width of the 95% range from resampling the trips inside one group, in minutes; up to 80 groups per band):

| Group size | Hour groups: median | Hour groups: 90th percentile | Block groups: median | Block groups: 90th percentile |
|---|---|---|---|---|
| 30–49 | 5.5 | 11.1 | 5.6 | 11.6 |
| 50–99 | 4.7 | 9.2 | 4.7 | 9.5 |
| 100–199 | 3.8 | 7.5 | 3.1 | 6.1 |
| 200–499 | 2.7 | 5.2 | 2.3 | 4.9 |
| 500+ | 1.9 | 3.7 | 1.6 | 3.2 |

**Reading.**

- Accuracy on later trips hardly depends on the minimum size. A larger size is slightly worse on error and pinball loss and gives about 0.3 points more coverage.
- The case for a larger size for the safe time is reliability: a block group of 30 to 49 trips gives a safe time that is uncertain by about 11.6 minutes in width, and one of 100 to 199 trips by about 6.1.
- The cost is more answers from the borough: at 100, the safe time comes from the borough for 14.0% of test trips, against 5.3% at 30.
- The ranges treat trips inside a group as independent, but trips on one day share traffic, so they are probably too narrow.

**A side effect of the choice.** With the typical time at 30 and the safe time at 100, the typical time can come from a zone-hour group and the safe time from the borough. On the test trips, 22 of 80,077 (0.03%) had a typical time above the safe time, with a lowest buffer of −0.1 minute. All 22 are in zone 145 (Long Island City/Hunters Point), answered from the borough. With 30 for both, there were none (lowest buffer 2.8 minutes).

**Options considered:** 30 for both; 30 for the typical time and 100 for the safe time; 50 for both; 100 for both.

**Decision (2026-12-02): 30 trips for the typical time, 100 trips for the safe time.** Reason (owner): it is the option written in the brief (open decision 1). The evidence above was added by Claude. The table also shows the number of trips and a bootstrap interval for each safe time.

**Limits.**

- The guard for a typical time above its safe time is decided in "Check 8".
- One split only, and the size was chosen on the same test period.
- The check is in `src/checks_min_group_size.py`.

## Check 8: the guard rule for a typical time above its safe time

**Question.** With the typical time at 30 trips and the safe time at 100, 22 test trips (0.03%) had a typical time above the safe time (lowest buffer −0.1 minute). All 22 were in zone 145 (Long Island City/Hunters Point), where the safe time came from the borough. A buffer below zero cannot be shown. What should the table do?

**Options considered:**

| Option | What the table does |
|---|---|
| A | If the borough safe time is below the typical time, use the zone's own block figure (30 or more trips) |
| B | Always use the larger of the borough safe time and the zone's own block safe time (30 or more trips) |
| C | Keep the numbers and mark the group "typical above safe" |

**Decision (2026-12-02): option B.** Reason (owner): it is a safe choice, in line with the cautious safe time rule.

**Evidence** (built on March to September 2025, tested on October to December 2025: 80,077 trips, 88 days; ranges from resampling whole days, 2,000 times):

| Safe time | Share within it (target 90%) | Pinball loss | Average safe time (minutes) |
|---|---|---|---|
| Size 30 | 84.23% | 2.383 | 63.63 |
| Size 100, no guard | 84.50% | 2.404 | 63.98 |
| Size 100, guard B | 84.80% | 2.393 | 64.11 |
| Guard B minus no guard | +0.29 (+0.25 to +0.34) | −0.01 (−0.02 to −0.01) | +0.13 (+0.12 to +0.14) |

The guard changes the safe time of 2,521 test trips (3.1%), by 4.0 minutes on average and 16.0 at most. The 22 trips with a typical time above the safe time become 0, and the lowest buffer is 3.4 minutes.

**Reading.**

- The guard fixes the problem and also improves the two measures slightly.
- It also raises safe times in places where the borough figure was not below the typical time, so it is a cautious rule that only partly corrects the coverage shortfall (open decision 15).
- The effect was measured on one split.

**Limits.**

- It adds to the safe time of 3.1% of trips, by 4 minutes on average, and a rider is told to allow a little more.
- The check is in `src/checks_min_group_size.py`.

## Check 9: what the table answers on a holiday

**Question.** Holidays are their own day type, with 9,300 trips on 11 days in 2025. What should the baseline table answer for a trip on a holiday?

**The holidays in 2025** (trips, median minutes): Christmas Day 525 and 32.1; Independence Day 586 and 34.4; New Year's Day 912 and 33.1; Memorial Day 1,211 and 35.2; Martin Luther King Jr. Day 783 and 35.6; Labor Day 1,089 and 36.1; Thanksgiving Day 511 and 36.6; Columbus Day 883 and 39.7; Washington's Birthday 731 and 40.0; Veterans Day 878 and 46.3; Juneteenth 1,191 and 53.8.

**How big a holiday-only table would be** (weekend time blocks):

| Earlier holidays used | Trips (days) | Zone-block groups | with 30+ trips | with 100+ | Trips in groups of 30+ | of 100+ |
|---|---|---|---|---|---|---|
| March to September | 4,077 (4) | 401 | 35 | 4 | 49.2% | 14.1% |
| January to September | 6,503 (7) | 454 | 59 | 10 | 65.2% | 26.9% |

At borough level, 98% to 99% of trips are in groups of 30 or more; at city level, 100%.

**Test.** The four holidays of October to December (Columbus Day, Veterans Day, Thanksgiving Day, Christmas Day): 2,797 trips on 4 days. Because there are only 4 days, no range is given. The weekday and weekend tables are built from March to September, with the decided layout, minimum sizes (30 and 100) and the guard rule.

| Option | Typical error (minutes) | Share within the safe time (target 90%) | Pinball loss | Average safe time (minutes) |
|---|---|---|---|---|
| 1. Weekday table | 13.86 | 96.8% | 2.97 | 65.8 |
| 2. Weekend table | 8.35 | 89.9% | 2.59 | 53.7 |
| 3. Holidays March to September only | 8.72 | 91.9% | 2.89 | 58.6 |
| 4. Holidays January to September | 8.64 | 88.4% | 2.83 | 54.4 |

Share within the safe time, by holiday (the actual median and 90th percentile of the day in brackets):

| Holiday | Weekday | Weekend | Holidays Mar–Sep | Holidays Jan–Sep |
|---|---|---|---|---|
| Christmas Day (32.1 / 44.2) | 99.2 | 99.2 | 99.4 | 99.2 |
| Columbus Day (39.7 / 53.1) | 98.5 | 95.1 | 96.5 | 94.8 |
| Thanksgiving Day (36.6 / 53.1) | 98.2 | 96.7 | 97.5 | 94.5 |
| Veterans Day (46.3 / 69.8) | 92.7 | 75.1 | 79.5 | 72.0 |

**Reading.**

- The weekend table does as well as a holiday-only table. The holiday-only tables are thin: most zone groups have under 30 trips.
- The weekday table looks safe, but only because its safe times are about 12 minutes longer. Its typical time is 5 minutes off.
- Holidays differ from each other. Veterans Day was slow, like a weekday, and every option except the weekday table covered only 72% to 80% of its trips.
- The test has 4 days, so the evidence is thin either way.

**Options considered:** the weekend table; a holiday-only table; no answer on holidays; the weekend typical time with the weekday safe time (not tested).

**Decision (2026-12-02): no answer on a holiday. The table shows "not enough data for a holiday".** Reason (owner): there is too little data; with several years it would not be a problem, but the scope is 2025 to 2026.

**Consequences.**

- With decision D2 (both days of a weekend holiday are marked), Friday 3 July and Saturday 4 July 2026 both get no answer.
- Holiday trips cannot be scored against the baseline, so a model must be compared with it on non-holiday trips only (the scoring decision, open decision 8).
- The rule is revisited when more years of holidays exist.

**Limits.** Four test days and 2,797 trips. The check is in `src/checks_holidays.py`.

## Scoring: the metrics

**Question.** How is the baseline scored, so that a model can later be compared with it?

**What a good table looks like.** The typical time should be close to what trips really take. The safe time promises that 9 trips in 10 arrive within it. The share within the safe time can be made perfect by giving very long safe times (a safe time of 5 hours would cover every trip), so it is always read together with the average safe time. Real example from the holiday check: the weekday table covered 96.8% of the holiday trips, with an average safe time of 65.8 minutes; the weekend table covered 89.9%, with 53.7 minutes.

**The metric set (decided 2026-12-02, option C).** All on the same non-holiday trips, each with the number of trips and a 95% range from resampling whole days (trips on one day share the same traffic):

| For | Number | Meaning |
|---|---|---|
| Typical time | Average error per trip (minutes) | The average gap between the real time and the table's median |
| Typical time | Group median difference (minutes) | The table's median against the actual median of the same group, for groups with 100 or more test trips |
| Safe time | Share within it (%) | Should be about 90 |
| Safe time | Average safe time (minutes) | What a rider is asked to allow; read together with the share within it |
| Safe time | Pinball loss | One number: a trip longer than the safe time costs 0.9 per minute, a safe time that was too long costs 0.1 per minute |

**Breakdowns.** Each number is also shown by borough, day type, period (January–February and March–December), time block, and by the level the answer came from (zone or a fallback). A cell with fewer than 100 test trips is not shown. With many cells, some will look poor by chance, so the worst cell is not highlighted without a check.

**Options considered:** a minimal set (average error; share within and average safe time); that set plus the pinball loss; and that set plus breakdowns.

**Decision (2026-12-02): the third set.** Reason (owner): the pinball loss is a good single number for comparing models, and the breakdown shows where the baseline is weak.

**Limits.** The earlier checks used these measures before they were decided. The split for the final test is not decided.

## Scoring: the split

**Question.** On which trips is the baseline scored, so that the result says something about trips the table has not seen?

**Options considered:**

| Option | What | Trade-off |
|---|---|---|
| A. Train on 2025, test on 2026 | Nothing in between | Simplest; no spare period for choosing settings |
| B. One validation block, then retrain | Choose on October to December 2025, retrain on all of 2025, test on 2026 | Keeps 2026 clean; the block was already used for the baseline decisions |
| C. Rolling monthly folds in 2025 | Test each month on the months before it, then retrain on all of 2025 and test on 2026 | Uses the whole year; more work; early months have little training data |
| D. Random whole weeks | Test on random weeks | Removes same-day leakage; does not fix drift |

**Decision (2026-12-02): option C.** Reason (owner): it captures the variation between months better and gives an idea of how the baseline and the models behave on unseen data.

**Evidence already seen.** With a table built from all earlier months and tested on the next month, the share of trips within the safe time (target 90%) was: April 84.0%, May 72.1%, June 81.2%, July 88.9%, August 88.6%, September 84.4%, October 83.4%, November 85.6%, December 81.2%. A single split would have shown only one of these.

**Cautions (Claude's).**

- The folds do not prevent overfitting. Overfitting comes from choosing settings again and again on the same months. The untouched 2026 test stays the one clean result.
- The early folds have little training data. With two periods, April is tested from a March-only table, and February from a January-only table.
- The folds share training data, so the average over the folds is not a clean estimate. The spread across the months is the useful part.
- With one year, no month is tested twice, so seasonal behaviour cannot be learned until 2026.

**Fold details (a proposal, not decided).**

- March–December period: test April to December, each on a table built from the months of that period before it.
- January–February period: test February on a table built from January.
- Score each fold with the decided metric set and show the spread across the folds.
- Every setting chosen on the folds is fixed before 2026 is touched (decision D3).

**How thin the folds are** (checked before confirming):

| Test month | Table built from | Training trips | Test trips | Typical time answered from an hour group | Safe time answered from a zone-block group |
|---|---|---|---|---|---|
| April | March | 28,884 | 29,500 | 40.1% | 42.6% |
| May | March–April | 58,384 | 34,240 | 61.0% | 63.4% |
| June | March–May | 92,624 | 29,673 | 72.6% | 73.7% |
| July | March–June | 122,297 | 24,459 | 77.8% | 78.7% |
| August | March–July | 146,756 | 25,417 | 78.8% | 79.0% |
| September | March–August | 172,173 | 26,521 | 84.4% | 84.6% |
| October | March–September | 198,694 | 28,030 | 87.3% | 87.7% |
| November | March–October | 226,724 | 24,925 | 86.6% | 87.5% |
| December | March–November | 251,649 | 27,122 | 86.5% | 86.9% |
| February | January | 20,490 | 19,101 | 31.0% | 32.5% |

In the early folds most trips are answered from the borough or the city, not from the zone-level layout. So the early scores partly measure the fallback tables, and they are not comparable with the later ones.

**Fold details confirmed (2026-12-02).**

- All folds are kept, with an expanding training window (every earlier month of the same period).
- The early folds are kept and flagged as thin. The headline number comes from the late folds. The cut-off for "late" is Claude's proposal: September to December, where the table was built from 172,173 trips or more and at least 84.4% of the test trips were answered from the zone level.
- Holiday trips are left out of both the training and the test.
- The January–February period has one fold, too thin to judge, so that table is tested only on 2026.
- Every setting chosen on the folds is fixed before 2026 is touched (decision D3).

**Options considered for the early folds:** keep all folds equal; start at July; keep all folds and headline the late ones. Chosen: the third.

**Still open.** Nothing: the 2026 months January to September were downloaded on 2026-12-02.

## The baseline table (`src/summary.py`)

**Written:** 2026-12-02. Draft by Claude. The rules of the table are the project owner's decisions listed above. Lines marked "Reading" are Claude's interpretation, not proven facts.

**What the script does.** `python src/summary.py 2025` reads `trips_2025.parquet` and builds the table once for each period (January–February and March–December), using the code in `src/baseline.py`. It saves `data/processed/summary_2025.parquet`: **25,248 rows**, one for each period, pickup zone (263 zones), day type (weekday or weekend) and hour (2 × 263 × 2 × 24). Holidays have no rows: the table gives no answer on a holiday.

**The columns.**

| Column | Meaning |
|---|---|
| `period`, `pickup_zone_id`, `pickup_zone`, `borough`, `day_type`, `hour`, `block` | Which row it is |
| `typical_minutes`, `typical_trips`, `typical_level` | The typical time, the trips it rests on, and the level it came from (zone x hour, zone x block, borough x block or city x block) |
| `safe_minutes`, `safe_low`, `safe_high`, `safe_trips`, `safe_level` | The safe time, its 95% range, the trips it rests on, and its level (zone x block, borough x block, city x block, or zone x block with the guard) |
| `buffer_minutes` | Safe time minus typical time |
| `guard_applied`, `fallback_used` | Whether the guard raised the safe time, and whether any answer came from a wider group than the zone |

**Example row** (Mar–Dec, pickup zone 230 Times Sq/Theatre District, weekday, 08:00): typical 59.0 minutes (853 trips, zone x hour), safe 73.5 minutes (95% range 73.1 to 74.1; 4,828 trips, zone x block), buffer 14.5 minutes.

**Evidence (2025).**

| Check | Result |
|---|---|
| Rows | 25,248, as expected |
| Typical or safe time missing | none |
| Typical time above the safe time | none; the smallest buffer is 2.5 minutes (median 13.4, largest 60.6) |
| Rows where the guard raised the safe time | 765 |
| The saved file read back | the same number of rows |
| Two runs | give the identical table, including the 95% ranges |

Share of the 2025 trips whose answer comes from each level (the table weighted by trips): typical time, zone x hour 85.5%, zone x block 9.7%, borough x block 4.7%, city x block 0.1%; safe time, zone x block 85.9%, guard 3.4%, borough x block 10.5%, city x block 0.3%. Counted by rows, 92% of rows use a fallback, because most rows are rare zone-hour combinations.

Width of the 95% range of the safe time, by level (minutes): borough x block median 2.9 (smallest 0.4, largest 20.3); city x block 1.1; zone x block 4.5 (1.2 to 37.5); zone x block with the guard 10.1 (2.7 to 42.5).

**A problem found and fixed.** Two runs gave different 95% ranges (differences up to 23 minutes), though the typical and safe times were the same. DuckDB returns trips in a different order each run, and the resampling picks trips by position. The trips are now sorted when read, and two runs give the identical file.

**Reading.**

- The table works as designed. 85% to 86% of trips are answered at zone level.
- A rare zone gets a wide answer. For example, pickup zone 5 (Arden Heights, Staten Island) on a weekend at 03:00 is answered from the whole city (typical 32.6 minutes, safe 45.3), because Staten Island has too few trips in that block. A zone that far from JFK is probably slower than that. The `fallback_used` column marks such rows. The brief's idea of using a zone's usual distance for fallbacks is not built.

**Limits.**

- The 95% ranges resample trips, but trips on one day share the same traffic, so the ranges are probably too narrow.
- The cautious safe time (decision 2026-12-01) is applied in the table, but the earlier checks in this report were run without it.
- The table is built from 2025 only.
- The summary of the 2026 test is not run (decision D3).

## Scoring the baseline (`src/score_baseline.py`)

**What the script does.** `python src/score_baseline.py 2025` runs the folds decided on 2026-12-02. For each test month it builds the table from the earlier months of the same period with the same code as `summary.py`, and scores that month's trips with the decided metrics. It saves `data/processed/baseline_scores_2025.parquet` (37 rows), so a model can be compared with it. Holiday trips are left out. Ranges come from resampling whole days, 1,000 times.

**Every fold** (typical error in minutes; share within the safe time, target 90%; average safe time in minutes; the early folds are thin):

| Fold (period) | Training trips | Test trips | Typical error | Within the safe time | Average safe time |
|---|---|---|---|---|---|
| April (Mar–Dec) | 28,884 | 29,500 | 7.58 (7.20 to 8.04) | 90.6% (88.6 to 92.4) | 63.4 |
| May | 58,384 | 34,240 | 8.91 (8.08 to 9.73) | 78.1% (73.9 to 82.3) | 61.8 |
| June | 92,624 | 29,673 | 8.28 (7.62 to 9.03) | 85.7% (82.0 to 88.9) | 63.9 |
| July | 122,297 | 24,459 | 7.64 (7.23 to 8.11) | 91.4% (89.2 to 93.5) | 64.6 |
| August | 146,756 | 25,417 | 7.57 (7.18 to 7.94) | 91.0% (88.9 to 93.1) | 64.3 |
| September | 172,173 | 26,521 | 8.07 (7.40 to 8.75) | 87.1% (84.4 to 89.7) | 65.2 |
| October | 198,694 | 28,030 | 8.59 (7.79 to 9.78) | 86.1% (82.1 to 89.3) | 65.6 |
| November | 226,724 | 24,925 | 8.04 (7.28 to 8.87) | 88.0% (85.0 to 90.8) | 64.0 |
| December | 251,649 | 27,122 | 8.93 (8.22 to 9.70) | 84.2% (80.5 to 87.9) | 64.7 |
| February (Jan–Feb) | 20,490 | 19,101 | 7.26 (6.54 to 8.12) | 85.7% (81.5 to 89.2) | 57.1 |

**Headline: September to December** (the late folds; 106,598 trips on 117 days):

| Number | Value (95% range) |
|---|---|
| Typical error per trip | 8.42 minutes (8.02 to 8.83) |
| Difference between the table's median and the actual median (43 groups with 100+ test trips) | 3.81 minutes (no range) |
| Share within the safe time (target 90%) | 86.3% (84.7 to 87.8) |
| Average safe time | 64.9 minutes |
| Pinball loss | 2.350 (2.215 to 2.517) |

Share within the safe time by fold: September 87.1%, October 86.1%, November 88.0%, December 84.2%.

**Breakdowns of the headline** (cells with fewer than 100 test trips are not shown; share within the safe time, average safe time):

| By | Value | Trips | Typical error | Within the safe time | Average safe time |
|---|---|---|---|---|---|
| Borough | Manhattan | 89,300 | 8.69 | 85.2% (83.5 to 86.9) | 68.5 |
| | Queens | 13,410 | 6.47 | 92.5% (91.3 to 93.7) | 43.8 |
| | Brooklyn | 3,806 | 8.76 | 89.6% (88.2 to 91.1) | 55.0 |
| Day type | Weekday | 74,052 | 8.92 | 85.9% (83.8 to 87.9) | 68.9 |
| | Weekend | 32,546 | 7.28 | 87.3% (84.7 to 89.6) | 55.7 |
| Time block | Weekday 07–11 | 16,570 | 8.87 | 83.2% (80.6 to 85.8) | 63.8 |
| | Weekday 14–17 | 25,893 | 10.66 | 85.0% (81.8 to 87.7) | 82.9 |
| | Weekday 18–19 | 5,163 | 9.13 | 83.3% (78.6 to 87.6) | 64.6 |
| | Weekend 00–09 | 9,177 | 6.63 | 83.2% (77.7 to 88.3) | 42.7 |
| | Weekend 18–20 | 2,976 | 7.42 | 80.4% (76.1 to 84.4) | 53.7 |
| | Weekend 10–11 | 3,108 | 7.50 | 93.1% (90.2 to 95.7) | 54.7 |
| Level of the typical time | Zone x hour | 91,897 | 8.48 | 85.8% | 66.8 |
| | Zone x block | 9,565 | 6.93 | 89.4% | 54.3 |
| | Borough x block | 5,054 | 10.04 | 89.6% | 50.8 |
| Level of the safe time | Zone x block | 92,403 | 8.48 | 85.7% | 66.5 |
| | Zone x block with the guard | 3,088 | 7.58 | 87.3% | 60.9 |
| | Borough x block | 10,993 | 8.08 | 91.5% | 52.4 |

Not shown here: the other time blocks and the city level (114 trips), in the saved file. By period over all folds: January–February 85.7% (19,101 trips), March–December 86.6% (249,887 trips).

**Reading.**

- The safe time covers 86% of later trips against the 90% target. In the earlier checks, without the cautious rule and the guard, it was about 82% to 85%, so the two rules help a little. The shortfall is not closed (open decision 15).
- The coverage changes from month to month (78.1% in May, 91.4% in July), as found before.
- Manhattan, where most trips are, is the weakest borough (85.2%). Queens is above the target (92.5%) with a much shorter average safe time (43.8 minutes).
- With about 17 breakdown cells, some will look weak by chance, so the lowest cell is not highlighted. The blocks at the low end (weekend 18–20 at 80.4%, weekday 07–11 and 18–19, weekend 00–09) agree with the block check in this report, but each range is wide.
- The difference between the table's median and the actual median rests on 43 groups, mostly in Manhattan.

**Limits.**

- One year, so each month is tested once. The folds share training data.
- The early folds mostly measure the fallback tables.
- The final test on 2026 has not been run (decision D3). The 2026 months January to September are downloaded; October to December are not yet published.

## Still open in this stage

- The time block cut points (the weak blocks in Check 2). A decision for the model stage, with the table built as it is.
- The owner's check of this report.
- The 2026 months are downloaded (January to September, decision record 2026-12-02); the final test on them is not run (decision D3).

## Limits

- One year of data and one split (January to September against October to December). The ranges only reflect day-to-day variation inside the test period.
- Holiday trips are left out of the checks.
- The checks used the same kinds of measures as the decided scoring metrics (average error, share within the safe time, pinball loss), before the metric set was decided.
- The checks are in `src/checks_time_blocks.py`, `src/checks_baseline_layouts.py` and `src/checks_coverage.py`.
