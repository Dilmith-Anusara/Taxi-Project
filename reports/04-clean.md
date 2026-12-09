# Stage 4: Cleaning the data

**Status:** the cleaning rules are decided and `src/clean.py` is finished for 2025 (all 7 steps). The project owner has not yet checked this report.
**Last updated:** 2026-12-02

*Draft written by Claude from the project record. The project owner has confirmed the Rule 2 reason (2026-11-29); the rest is not yet checked. Decisions are the owner's. Lines marked "Reading" are Claude's interpretation, not proven facts.*

## Goal of this stage

The project asks how long a yellow taxi usually takes to reach JFK from each pickup area, and how much extra time a rider should allow. Cleaning removes records that cannot answer this question. Rules are applied in a fixed order, and each one is recorded with its reason and the number of rows it removes.

## Data used

NYC TLC yellow taxi trips, all 12 monthly files of 2025. Only trips that **end at JFK** (dropoff zone 132) are counted. 2026 data is kept for testing and is not explored.

## Summary so far

| Step | Rows removed | Rows left |
|---|---|---|
| All 2025 trips to JFK | | 457,400 |
| Rule 0: clock-change correction (3 trips corrected, 2 of them left after rule 1) | 0 | 457,400 |
| Rule 1: starts and ends at JFK | 108,208 (23.7%) | 349,192 |
| Rule 2: duration zero or less | 3,094 (0.9%) | 346,098 |
| Rule 3, distance check | 6,781 (2.0%) | 339,317 |
| Rule 3, fast-speed check (60 mph or more) | 158 (0.05%) | 339,159 |
| Rule 3, slow-speed check (below 5 mph) | 550 (0.16%) | 338,609 |
| Rule 3, tiny-trip fare check | 2,792 (0.82%) | 335,817 |
| Rule 4: 3 hours or more | 67 (0.02%) | 335,750 |
| Rule 5: negative fare (reversals) | 7,345 (2.19%) | 328,405 |
| Rule 6: pickup zones 264 and 265 | 743 (0.23%) | 327,662 |

These counts come from one run of all rules in order **†**. `src/clean.py` reproduced every count on 2026-12-02 (see "The cleaning script, step 4"). The sections below show the counts at the time each rule was decided; after the clock correction, those after rule 2 are one higher, and rule 2 removes one fewer.

## How far to trust these numbers

- The counts in the summary table first came from exploration. `src/clean.py` reproduced them on 2026-12-02 (all 2025 files, steps 1 to 4). The script also saves them, by rule and month, in `data/processed/cleaning_log_2025.parquet` (step 7).
- Most are from `notebooks/01_first_look.ipynb`. Numbers marked **†** were calculated by Claude outside the notebook.
- The row counts in the summary table come from one run of all rules on 2026-12-01. That query is not saved in the project.
- Intervals (how uncertain a number is) exist only for the typical and safe time over all trips, in "Checks on the rules" below. Other figures have none yet.

## Starting point: problems found

Counted among the 349,192 trips left after rule 1, before rule 2. The cut-offs were used only for counting. One trip can appear in several rows.

| Possible problem | Trips |
|---|---|
| Duration over 0 and under 1 minute | 3,214 |
| Distance of zero | 3,931 |
| Distance over 0 and under 0.5 mile | 4,054 |
| Longer than 120 minutes | 977 |
| Longer than 180 minutes | 458 |
| Fare of zero or less | 7,511 |
| Payment type "no charge" | 2,146 |
| Payment type "dispute" | 9,703 |
| Unknown pickup zone (264 or 265) | 849 |
| Pickup on 1–4 January (before congestion pricing began) | 3,896 |

---

## Rule 1: trips that start and end at JFK

**Decided:** 2026-11-25

**Question.** Should a trip from JFK to JFK stay in the data?

**What we saw.**

- 108,208 of 457,400 trips to JFK also start at JFK (23.7%).
- 81,689 of them were under 1 minute, under 0.5 mile, or had a fare of zero or less **†**.
- 26,519 passed all three checks. Their median time was 9.8 minutes and their 90th percentile was 29.0 minutes **†**.

**Reading.** Most of these records do not look like normal drives. Some may be real.

**Options considered.**

1. Remove all JFK to JFK trips.
2. Remove only the ones that fail the checks.
3. Move them all to a separate file.

**Decision: option 1, remove all.**

**Reason.** The question is about reaching JFK from a pickup area. A rider who is already at JFK is outside that question. One simple rule also needs no cut-off values. The raw files are unchanged, so these trips can still be studied.

**Condition to keep a trip.** `PULocationID <> 132`

**Limit.** The project gives no answer for a trip that starts at JFK.

---

## Rule 2: duration of zero or less

**Decided:** 2026-11-28

**Question.** Should trips whose dropoff time is the same as, or earlier than, the pickup time stay in the data?

**What we saw.**

- 3,095 of 349,192 trips (0.9%): 3,092 with zero duration and 3 with negative duration.
- 3,089 of them were recorded by vendor 7 (Helix, one of the companies that supplies the trip records). These are **all** of vendor 7's trips in this data.

Vendor 7 compared with the other vendors:

| | Vendor 7 | Others |
|---|---|---|
| Trips | 3,089 | 346,103 |
| Median distance (miles) | 17.2 | 17.0 |
| Fare in dollars: 10th percentile, median, 90th percentile | 70, 70, 70 | 61.2, 70, 84.7 |

Share of each borough's trips lost by removing vendor 7: Manhattan 1.0%, Queens 0.6%, Brooklyn 0.2%. Manhattan's share of all trips changes from 83.6% to 83.5%.

**Reading.** Vendor 7's distances look normal, so these trips probably happened and the dropoff time is wrong. This is not proven.

**Options considered.**

1. Remove them as a rule of their own.
2. Merge them into a rule about a minimum duration.
3. Fill in estimated durations.

**Decision: option 1, remove them.**

**Reason.** A duration of zero or less is not realistic. Duration is what the project predicts, so there is nothing to learn from these rows.

**Condition to keep a trip.** `tpep_dropoff_datetime > tpep_pickup_datetime`

**A check that was asked about: what if a trip passes midnight?** The condition compares the full date and time, not just the clock time. In May 2025, 93 trips in this data crossed midnight and all 93 were kept **†**. The longest lasted 1,439 minutes (about 24 hours) **†**, which is a matter for a later rule about very long trips.

**Check on the result.** May 2025 has 37,475 trips after rules 1 and 2.

**Limits.** All vendor 7 trips disappear from the data. The effect by zone and by hour is counted in "Checks on the rules" (trip counts only).

---

## Rule 3: very short trips

**Question.** Which short trips cannot be real?

### Step 3.1: Is a time limit enough?

**First idea.** Remove trips under 5 minutes, and look at how trip times are spread before choosing a number.

**What we saw.** On weekdays 14:00–17:59, the lowest median among the near-JFK Queens zones with at least 50 trips was 4.7 minutes (from the notebook; Springfield Gardens South left out because its records look wrong).

**Conclusion.** A 5-minute limit would remove about half of the trips from that zone, and they may well be real. Time alone cannot show whether a trip is real. Distance and pickup zone are needed too.

### Step 3.2: What do trips of 15 minutes or less look like?

The 15 minutes is only a window for looking. It is not a removal rule.

**Prediction before plotting.** Most short Manhattan trips would be far to the right and low: long distance in little time.

**What we did.** Drew distance against time, one plot per borough, with a guide line at 60 miles per hour.

**Check.** 12,979 trips of 15 minutes or less plus 333,118 longer trips equals 346,097, so no trip was lost.

| Borough | Trips of 15 min or less | Under 3 miles **†** | Faster than 60 mph **†** |
|---|---|---|---|
| Queens | 11,883 | 5,755 | 84 |
| Brooklyn | 568 | 133 | 12 |
| Manhattan | 358 | 290 | 20 |
| Unknown | 105 | 87 | 0 |
| N/A | 48 | 5 | 0 |
| Bronx | 17 | 3 | 3 |

Four Queens trips longer than 30 miles fall outside the plot.

**Figure.** Not saved to `figures/` yet.

**Result against the prediction.** Only partly as predicted. 20 of the 358 Manhattan trips were faster than 60 mph, and 17 of those were also longer than 12 miles. Most (290, or 81%) were under 3 miles.

**Reading.**

- A Manhattan trip under 3 miles seems too short to reach JFK. Many of these may have the wrong dropoff zone recorded. The data cannot confirm this.
- Queens has zones next to JFK, so many of its short trips can be real.
- A trip of 1.5 miles in 8 minutes has a normal speed. Only its pickup zone shows that something is wrong.

### Step 3.3: How far is each zone from JFK?

**Two checks being considered.**

| Check | Uses | Question |
|---|---|---|
| Speed | distance and time | Could a taxi go that fast? |
| Distance | distance and pickup zone | Is it far enough to get from there to JFK? |

**Options for the distance of a zone.**

| Option | Good | Bad |
|---|---|---|
| A. Usual (median) distance from past trips | Uses data already available | Wrong where a zone's records are wrong or very few |
| B. Official TLC zone map: shortest straight line to JFK | Does not depend on the taxi meter | Only a minimum, because roads are longer; tells little for zones next to JFK |
| C. One minimum per borough | Very simple | Boroughs mix near and far zones |

**Decision (2026-11-29): use the map (option B), read with Python (`pyshp`, `shapely`).** Option A may be used later as a cross-check.

**What we did.** Downloaded `taxi_zones.zip` from TLC and checked it: 263 zone outlines, measured in feet, with names and boroughs matching the zone lookup file for all 263. Zones 264 and 265 have no outline.

### Step 3.4: Distance from each zone to JFK

**What we saw** (shortest straight line between zone outlines, miles):

| Borough | Zones | Nearest | Middle | Farthest |
|---|---|---|---|---|
| Queens | 69 | 0.0 | 4.1 | 8.9 |
| Brooklyn | 61 | 1.2 | 6.8 | 9.8 |
| Manhattan | 69 | 8.2 | 9.9 | 14.8 |
| Bronx | 43 | 8.6 | 12.1 | 15.7 |
| Staten Island | 20 | 12.3 | 15.3 | 20.9 |
| EWR (Newark Airport) | 1 | 17.1 | 17.1 | 17.1 |

Seven Queens zones, JFK among them, are under 0.1 mile from JFK.

### Step 3.5: How many trips are shorter than the straight line?

**Idea.** A **margin** lets a trip be a little shorter than the minimum and still stay. A trip is removed if its distance is below the minimum minus the margin. Trying several margins shows whether the choice changes the result (a sensitivity check).

**What we saw** (346,097 trips after rules 1 and 2):

| Borough | Trips | No margin | 0.5 mile | 1 mile |
|---|---|---|---|---|
| Manhattan | 289,012 | 5,359 | 5,289 | 5,244 |
| Queens | 44,678 | 783 | 663 | 593 |
| Brooklyn | 11,264 | 817 | 796 | 781 |
| Bronx | 266 | 33 | 33 | 32 |
| EWR | 9 | 1 | 0 | 0 |
| Staten Island | 22 | 0 | 0 | 0 |
| Unknown and N/A (no map distance) | 846 | cannot be judged | | |
| **All** | **346,097** | **6,993** | **6,781** | **6,650** |

**Reading.** About 95% of the trips below the minimum are more than 1 mile below it, which is hard to explain by rounding. Brooklyn (7%) and the Bronx (12%) lose a larger share than Manhattan and Queens (about 2%). The reason is not known.

Zones where nothing can be removed because the limit is zero or lower, not counting JFK **†**:

| Margin | Zones | Trips from those zones |
|---|---|---|
| No margin | 5 | 7,350 |
| 0.5 mile | 9 | 8,121 |
| 1 mile | 11 | 8,198 |

### Decision: distance check (2026-11-30)

**Options considered:** no margin, 0.5 mile, 1 mile.

**Decision: 0.5 mile.** Remove a trip if its recorded distance is below the zone's minimum minus 0.5 mile.

**Reason.** A 0.5-mile margin allows for small meter or map errors while keeping the check working in more near zones than 1 mile would, and the choice changes few trips: 6,993 removed with no margin, 6,781 with 0.5 and 6,650 with 1 mile.

**Condition to remove a trip.** `trip_distance < min_miles - 0.5`

**Result.** 6,781 trips removed (2.0%); 339,316 left.

**Limits.**

- The margin is a judgement call. No source says how large meter or map errors are.
- Nothing is removed in 9 zones near JFK, or for trips with no map distance.
- The effect on medians and safe times has not been checked.

### Step 3.6: How fast were the trips?

**What was measured.** Average speed over the whole trip: distance divided by duration. It is wrong if either recorded value is wrong. Counted on the 339,316 trips left after the distance check.

| Speed (mph) | Trips | Share | Median miles | Median minutes |
|---|---|---|---|---|
| under 25 | 239,356 | 70.54% | 16.9 | 56.7 |
| 25 to under 40 | 91,349 | 26.92% | 17.3 | 34.6 |
| 40 to under 50 | 7,979 | 2.35% | 16.7 | 23.8 |
| 50 to under 60 | 474 | 0.14% | 10.0 | 11.7 |
| 60 to under 70 | 64 | 0.02% | 0.2 | 0.2 |
| 70 to under 80 | 22 | 0.01% | 0.1 | 0.1 |
| 80 to under 100 | 6 | under 0.01% | 23.6 | 16.2 |
| 100 or more | 66 | 0.02% | 18.1 | 6.8 |

### Step 3.7: A closer look at the 158 trips at 60 mph or more

**Prediction.** About a quarter of the 86 trips from 60 to 80 mph would cover 10 miles or more. **Result:** 17 of 86, about a fifth.

| Distance | 60 to 70 | 70 to 80 | 80 or more | All |
|---|---|---|---|---|
| under 1 mile | 34 | 17 | 13 | 64 |
| 1 to under 10 miles | 18 | 0 | 13 | 31 |
| 10 miles or more | 12 | 5 | 46 | 63 |
| All | 64 | 22 | 72 | 158 |

South Ozone Park (61), Springfield Gardens South (14) and Baisley Park (6), all next to JFK, account for 81 of the 158.

**Reading.**

- A speed limit catches tiny trips near JFK only when their speed happens to be high, so they probably need their own check.
- Some of the longer trips from 60 to 80 mph might be real. The time of day was not checked.

### Decision: speed check (2026-11-30)

**Options considered:** 60, 70, 80 and 100 mph.

**How the choice developed.** The first guess was about 60 mph. A limit of 70 was then considered, but a whole-trip average that high also seemed unrealistic. "0 to 100 km/h" was suggested as a reason and dropped, because it describes how fast a car accelerates, not a road limit.

**Decision: remove a trip if its average speed is 60 mph or more.**

**Reason.** An average of 60 mph or more over a whole trip is above the usual city highway limit (about 50 mph; general knowledge, not checked), so it is very unlikely to be correct. Only 158 trips (0.05%) are that fast; limits of 70 or 80 mph would remove 94 or 72.

**Condition to remove a trip.** `trip_distance / (duration in hours) >= 60`

**Result.** 158 trips removed; 339,158 left.

**Limits.**

- The exact limit is a judgement call.
- Some real fast trips may be removed. Compared with 70 mph, 60 mph removes 64 more trips, 12 of them 10 miles or more.
- The effect on medians and safe times has not been checked.

### Step 3.8: How slow were the trips?

**Concern.** Slow does not mean wrong. A taxi can sit in traffic, and those trips are what the safe time is meant to capture. So there is no clear physical lower limit.

**What we saw** (trips under 25 mph):

| Speed (mph) | Trips | Median miles | Median minutes | Under 3 miles | 2 hours or more |
|---|---|---|---|---|---|
| under 1 | 308 | 0.0 | 7.3 | 189 | 128 |
| 1 to under 3 | 114 | 12.5 | 383.9 | 28 | 84 |
| 3 to under 5 | 128 | 11.9 | 200.1 | 35 | 82 |
| 5 to under 10 | 3,079 | 15.2 | 97.7 | 211 | 354 |
| 10 to under 15 | 57,148 | 16.4 | 74.4 | 586 | 119 |
| 15 to under 25 | 178,579 | 17.1 | 52.8 | 1,171 | 29 |

### Step 3.9: When in the day do slow trips happen?

**Idea.** Real traffic jams should be more common at busy hours. Recording problems could turn up at any hour. Busy hours have more of every kind of trip, so a **rate** is compared (slow trips per 1,000 trips in those hours), not a count.

| Pickup hours | All trips | Under 3 mph per 1,000 | 3 to 5 mph per 1,000 | 5 to 10 mph per 1,000 |
|---|---|---|---|---|
| 14:00 to 17:59 | 120,382 | 1.3 (154 trips) | 0.4 (48) | 20.8 (2,501) |
| 23:00 to 01:59 | 2,191 | 9.6 (21 trips) | 1.8 (4) | 10.5 (23) |
| All other hours | 216,585 | 1.1 (247 trips) | 0.4 (76) | 2.6 (555) |

**Figure.** Not saved to `figures/` yet.

**Reading.**

- Trips from 5 to 10 mph peak in the afternoon (28.4 per 1,000 at 15:00), the slowest hours in the earlier time-of-day check. They behave like traffic.
- Trips under 3 mph and from 3 to 5 mph have about the same rate in the afternoon as in other hours. Ordinary traffic is unlikely to explain most of them.
- Trips under 3 mph are more common from 23:00 to 01:59 (rough 95% range: 6 to 15 per 1,000). The reason is not known.

### Decision: slow-speed check (2026-11-30)

**Options considered:** remove below 1, 3 or 5 mph, or set no lower limit.

**How the choice developed.** The first leaning was 3 mph, because it is slower than walking. The time-of-day check then showed that trips from 3 to 5 mph behave like those under 3 mph, and the choice moved to 5 mph.

**Decision: remove a trip if its average speed is below 5 mph.**

**Reason.** Unlike trips from 5 to 10 mph, trips under 5 mph don't become more common in the busy afternoon, and more than half (294 of 550) last 2 hours or more. So they are more likely recording problems than real journeys.

**Condition to remove a trip.** `trip_distance / (duration in hours) < 5`

**Result.** 550 trips removed (0.16%); 338,608 left.

**Limits.**

- Some real slow trips may be removed, which can only lower the safe time.
- Weekdays and weekends were mixed.
- The hour groups were chosen after seeing the chart.
- The effect on medians and safe times has not been checked.

### Step 3.10: Tiny trips that pass the earlier checks

**Concern.** A trip of 0.1 miles in 0.4 minutes from Springfield Gardens South passes the distance and speed checks, because the zone touches JFK and its speed (15 mph) is normal. For looking, "tiny" means under 1 mile.

**Prediction.** Most tiny trips would cost about 5 to 15 dollars.

**What we saw** (2,917 of 338,608 trips are under 1 mile):

| Fare (dollars) | Trips | Median miles | Median minutes |
|---|---|---|---|
| 0 or less | 36 | 0.33 | 1.5 |
| over 0, under 10 | 87 | 0.53 | 1.8 |
| 10 to under 30 | 10 | 0.28 | 0.4 |
| 30 to under 60 | 25 | 0.08 | 0.1 |
| 60 or more | 2,759 | 0.06 | 0.1 |

Vendor 2 recorded 2,845 of them (10.3 per 1,000 of its trips); vendor 1 recorded 72 (1.2 per 1,000).

**Result against the prediction.** Wrong: 95% cost 60 dollars or more.

### Step 3.11: Which zones are affected?

All trips under 1 mile were removed here only as a test. Times are in minutes.

| Zone | Trips | Under 1 mile | Median: with → without | Safe time: with → without |
|---|---|---|---|---|
| South Ozone Park | 6,427 | 2,523 | 4.6 → 6.6 | 10.3 → 11.9 |
| Springfield Gardens South | 441 | 252 | 0.4 → 7.0 | 12.8 → 22.9 |
| Baisley Park | 359 | 75 | 7.8 → 9.0 | 15.3 → 16.6 |
| N/A (no map distance) | 608 | 32 | 42.8 → 44.9 | 73.1 → 73.8 |
| Howard Beach | 207 | 10 | 7.2 → 7.4 | 15.1 → 15.3 |

**Reading.** Tiny trips are concentrated near JFK and pull times down there. Keeping them could tell a rider to leave too late.

### Step 3.12: A fare limit that follows distance

**Idea.** A single dollar limit ignores distance, so compare each fare with what the meter could charge. TLC's [standard rates](https://www.nyc.gov/site/tlc/passengers/taxi-fare.page): 3.00 dollars to start, then 0.70 dollars per 1/5 mile when moving above 12 mph, or per 60 seconds when slow or stopped.

**Ceiling used:** `3.00 + 3.50 × miles + 0.70 × minutes`. It charges for distance and time together, while the meter charges one or the other, so it is generous.

**Prediction.** About 100 of the tiny trips would be above the ceiling.

| Distance (miles) | Trips | Above ceiling | Above ceiling + 0.70 | Above ceiling + 5 |
|---|---|---|---|---|
| under 0.5 | 2,691 | 2,630 | 2,630 | 2,630 |
| 0.5 to under 1 | 226 | 162 | 162 | 161 |
| 1 to under 2 | 671 | 347 | 347 | 340 |
| 2 to under 5 | 6,712 | 4,879 | 4,874 | 4,842 |
| 5 or more | 328,308 | 16,844 | 16,391 | 13,848 |

**Result against the prediction.** Wrong: 2,792 tiny trips are above the ceiling. A surprise was that most trips from 2 to 5 miles are above it too. The "5 or more" row includes Manhattan trips at the fixed JFK price, which does not follow the meter.

### Step 3.13: Why are so many fares above the ceiling?

The **rate code** records which price rule was used (see the data dictionary in `docs/`).

| Rate code | Under 1 mile: trips (above ceiling) | Median fare | 1 to under 5 miles: trips (above ceiling) | Median fare |
|---|---|---|---|---|
| 1, standard meter | 87 (10) | 4.40 | 927 (12) | 15.60 |
| 2, JFK fixed price | 51 (46) | 70 | 539 (508) | 70 |
| 5, agreed price | 2,747 (2,730) | 87 | 4,785 (4,583) | 86 |
| other or missing | 32 (6) | | 1,132 (123) | |

For trips from 1 to under 5 miles, the share above the ceiling was 42.1% at 00:00–05:59, 67.0% at 06:00–11:59, 80.4% at 12:00–17:59 and 66.3% at 18:00–23:59. The reason was not checked.

**Reading.**

- Standard meter trips are nearly all within the ceiling, so the formula works for them.
- High fares are mostly explained by agreed or fixed prices. A high fare alone does not prove a record is wrong.
- A tiny record with a high price is still doubtful: 0.06 miles in 6 seconds cannot be the ride that was paid for.

The rate code may help with cleaning, but it is recorded at the end of the trip, so it must not be used as a model input.

### Decision: tiny-trip fare check (2026-12-01)

**Options considered** (times for Springfield Gardens South, median / safe, minutes **†**):

| Option, for trips under 1 mile | Removed | Springfield Gardens South |
|---|---|---|
| No rule | 0 | 0.4 / 12.8 |
| A. remove all | 2,917 | 7.0 / 22.9 |
| B. remove rate codes 2 and 5 | 2,798 | 6.2 / 22.2 |
| C. remove fares above the ceiling + 0.70 | 2,792 | 6.2 / 22.2 |

Over all trips, the median moves from 49.9 to 50.1 minutes and the safe time from 74.9 to 75.0 under A, B and C **†**. B and C share 2,776 trips.

**Decision: option C.**

**Reason.** The fare points to a much larger ride than the one recorded (the typical tiny trip priced at 60 dollars or more shows 0.06 miles in 6 seconds), so its distance and time cannot be trusted. The ceiling comes from official rates and follows each trip's distance and time.

**Condition to remove a trip.** `trip_distance < 1 AND fare_amount > 3.00 + 3.50 × miles + 0.70 × minutes + 0.70`

**Result.** 2,792 trips removed (0.82%); 335,816 left.

**Limits.**

- The 1 mile and the 0.70 dollar allowance (one meter step) are judgement calls.
- Agreed or fixed prices can be high for good reasons, so some real short rides may be removed.
- 125 trips under 1 mile stay, 36 of them with a fare of zero or less, which the payment rule will look at.
- No intervals have been calculated.

### Step 3.14: Should the fare check cover longer trips?

**Question.** Are high-fare trips of 1 mile or more just priced differently, or are their records wrong?

**Prediction.** High-fare trips from 2 to 5 miles would take very different times from ordinary-fare ones.

"High fare" means above the ceiling plus 0.70 dollars.

| Distance (miles) | Fare | Trips | Median miles | Median minutes | Median mph | Median fare |
|---|---|---|---|---|---|---|
| 1 to under 2 | ordinary | 324 | 1.6 | 6.7 | 13.7 | 8.60 |
| 1 to under 2 | high | 347 | 1.5 | 3.0 | 32.6 | 86 |
| 2 to under 5 | ordinary | 1,838 | 3.5 | 10.8 | 19.1 | 14.70 |
| 2 to under 5 | high | 4,874 | 3.7 | 7.5 | 30.0 | 86 |
| 5 or more | ordinary | 311,917 | 17.1 | 51.6 | 20.2 | 70 |
| 5 or more | high | 16,391 | 12.4 | 30.2 | 23.1 | 85.70 |

**Result.** The prediction was right for trips from 1 to 5 miles: high-fare trips cover a similar distance in much less time.

### Step 3.15: A fair comparison within the same zone

**Idea.** Pickup zone and time of day could create a false difference (a **confounder**). So compare trips from the same zone, from 2 to under 5 miles, picked up from 12:00 to 17:59.

**Prediction.** The gap would get smaller.

| Zone | Trips: ordinary / high | Median miles | Median minutes | Gap in minutes (95% range **†**) |
|---|---|---|---|---|
| South Ozone Park | 222 / 1,746 | 3.3 / 3.3 | 8.5 / 6.6 | 1.9 (1.2 to 2.4) |
| Richmond Hill | 95 / 613 | 4.4 / 4.5 | 11.6 / 9.2 | about 2.4 (1.5 to 3.5) |
| Baisley Park | 39 / 39 | 3.1 / 3.1 | 10.0 / 6.0 | 4.0 (2.4 to 5.6) |

These three zones had at least 30 trips of each kind and hold 2,754 of the 3,556 trips passing these filters. The range comes from a bootstrap (re-drawing the trips 5,000 times).

**Other checks †.** The gap stays above zero for vendor 2 only (all three zones) and for weekdays only (South Ozone Park and Richmond Hill; Baisley Park has too few weekday trips).

**Result.** Mostly as predicted: the gap is smaller than the earlier 3.3 minutes in two zones, but larger in Baisley Park.

**Reading.** Location, distance and time of day do not explain the whole gap. The recorded times may be too short, or these trips may really be faster. The data cannot separate the two.

### Decision: keep high-fare trips of 1 mile or more (2026-12-01)

**Options considered:** keep them; remove those from 1 to 5 miles (5,221 trips); apply the fare check to all distances (21,612 trips).

**Decision: keep them.**

**How the reason developed.** The first reason was that the gap mostly got smaller. A smaller gap does not show the records are sound, so the reason was rewritten around what is unknown and what removal would cost.

**Reason.** In the same zone, distance and part of the day, these trips are still about 2 to 4 minutes quicker, but it cannot be told whether their times are recorded wrongly or the trips really were faster. Removing those from 1 to 5 miles would drop 71% of that data without proof.

**To do later.** Report results with and without these trips.

**Limit.** Times for zones near JFK may be somewhat short.

---

## Rule 4: very long trips

**Decided:** 2026-12-01

**Question.** At what length do trips stop looking real?

**Concern.** Long trips affect the safe time most directly. Bad-traffic trips are what it should capture, so removing too many would tell riders to leave too late. Because of the slow-speed check, every remaining trip averages at least 5 mph.

**Clues chosen.** Time of day (real traffic should bunch in the busy afternoon), distance, and vendor (a company that supplies the recording equipment, so an unusual share would suggest a recording problem).

**Prediction.** Long trips would stop looking like traffic from about 3 hours.

**What we saw** (335,816 trips):

| Duration | Trips | Median miles | Picked up 14:00–17:59 | Vendor 1 |
|---|---|---|---|---|
| under 1 hour | 234,913 | 16.9 | 23.9% | 17.7% |
| 1 to under 1.5 hours | 92,547 | 17.2 | 60.5% | 20.3% |
| 1.5 to under 2 hours | 7,848 | 17.6 | 84.1% | 21.1% |
| 2 to under 2.5 hours | 353 | 19.9 | 77.1% | 23.8% |
| 2.5 to under 3 hours | 88 | 20.0 | 71.6% (95% range 61 to 80 **†**) | 18.2% |
| 3 hours or more **†** | 67 | 23.0 | 32.8% (95% range 23 to 45) | 17.9% |
| All trips | 335,816 | | 35.4% | 18.5% |

The "3 hours or more" row merges two bands, because the band of 4 hours or more held only 15 trips, below the 30-trip minimum. The longest remaining trip was 724 minutes **†**.

**Result against the prediction.** As predicted: the afternoon concentration disappears from 3 hours.

**Reading.** Up to 3 hours, long trips behave like traffic. From 3 hours they do not, which fits recording problems such as a meter left running. Some may be real. Vendor shows no clear difference.

**Options considered** (safe time over all trips, in minutes **†**):

| Remove trips lasting | Removed | Safe time |
|---|---|---|
| no rule | 0 | 75.02 |
| 2.5 hours or more | 155 | 74.97 |
| 3 hours or more | 67 | 75.00 |
| 4 hours or more | 15 | 75.02 |

**Decision: remove trips lasting 3 hours or more.**

**Reason.** From 1.5 to 3 hours, trips are concentrated in the busy afternoon (72% to 84%), as real traffic would be. From 3 hours that share falls to 33%, about the same as for all trips (35%). This fits recording problems but does not prove it.

**Condition to remove a trip.** duration of 180 minutes or more.

**Result.** 67 trips removed (0.02%); 335,749 left.

**Limits.**

- Some removed trips may be real, for example during a storm or after an accident.
- Only 67 trips lie behind the 33%.
- Weekdays and weekends were mixed.
- Small groups, such as one zone at night, were not checked.

---

## Rule 5: reversed charges

**Decided:** 2026-12-01

**Question.** Which payment problems mean a trip record should not be used?

**Concern.** Payment type says how the money was handled, not whether the trip happened. It is only known after the ride, so it may help cleaning but must not be a model input.

**Prediction.** Cash trips would look least like the others.

**What we saw** (335,749 trips; each trip counted in the first group it fits):

| Group | Trips | Median miles | Median minutes | Safe time (minutes) | Median mph |
|---|---|---|---|---|---|
| negative fare | 7,345 | 16.4 | 47.2 | 74.5 | 19.7 |
| zero fare | 98 | 16.7 | 49.6 | 73.9 | 19.1 |
| no charge | 1,315 | 16.5 | 48.5 | 76.8 | 19.5 |
| dispute | 5,008 | 16.4 | 47.8 | 75.5 | 19.9 |
| flex fare | 38,703 | 17.1 | 44.4 | 68.5 | 21.6 |
| cash | 38,479 | 17.0 | 51.7 | 77.0 | 19.9 |
| card | 244,801 | 17.0 | 50.9 | 75.5 | 20.3 |

**Result against the prediction.** Wrong: cash looks very much like card. Flex fare differs most.

**Repeated trips †.** Trips with the same pickup time, dropoff time and pickup zone:

- 6,936 pairs have one negative and one positive row, all from vendor 2, with the same distance. The fares cancel to zero in 6,935.
- Payment type of the pairs: dispute 4,440; cash 1,730; no charge 716; mixed or card 50.
- 409 negative rows have no partner: 399 never had one among 2025 trips to JFK, and 10 lost it to the tiny-trip fare check.
- 14 other repeats have no negative row.

**Reading.** A negative row is the reversal of a charge, so the same trip appears twice. Apart from flex fare, the payment groups have times much like card trips. Why flex fare differs is checked in the section "Flex fare trips" below: where and when they happen explains it.

**Options considered** (safe time over all trips **†**):

| Option | Removed | Left | Safe time (minutes) |
|---|---|---|---|
| A. remove negative rows, keep the partner | 7,345 | 328,404 | 75.0 |
| B. remove both rows | 14,281 | 321,468 | 75.0 |
| C. keep all | 0 | 335,749 | 75.0 |

**Decision: option A.**

**How the reason developed.** The first reason was that this keeps real values and removes data that would hurt the model. It was made exact: the harm is counting one trip twice.

**Reason.** Negative-fare rows are reversals of a charge: 6,936 of the 7,345 sit beside a positive row for the same trip, so keeping both counts one trip twice. Removing the negative row keeps one record of that trip.

**Condition to remove a trip.** `fare_amount < 0`

**Result.** 7,345 rows removed (2.19%); 328,404 left.

**Limits.**

- 399 negative rows had no partner, so some real trips may be lost.
- The 14 repeats without a negative row stay.
- Small groups were not checked.

---

## Dispute, no-charge and zero-fare trips

**Decided:** 2026-12-01

**Question.** Should these trips be removed?

**First leaning.** Remove them, but first look at what they are like.

**What we saw †** (328,404 trips after rule 5; card trips are the comparison):

| | card | dispute | no charge | zero fare |
|---|---|---|---|---|
| Trips | 244,801 | 5,008 | 1,315 | 98 |
| Kept by rule 5 as the partner of a reversal | 3 | 4,440 | 716 | 1 |
| Minutes: 10th / median / 90th percentile | 29.1 / 50.9 / 75.5 | 19.9 / 47.8 / 75.5 | 15.2 / 48.5 / 76.8 | 13.5 / 49.6 / 73.9 |
| Miles: 10th / median / 90th percentile | 13.1 / 17.0 / 20.1 | 8.7 / 16.4 / 19.0 | 5.8 / 16.5 / 19.8 | 4.7 / 16.7 / 19.5 |
| Starting in Manhattan | 86% | 71% | 69% | 78% |
| Median minutes minus matched card trips (95% range) | 0 | +0.3 (0.0 to 0.6) | +1.4 (0.9 to 2.3) | −1.0 (−2.7 to 0.7) |

"Matched" means each trip is compared with card trips from the same zone, hour and weekday or weekend, where there are at least 30. This covers 4,373 dispute, 1,099 no-charge and 81 zero-fare trips.

Removing all three groups would leave the safe time over all trips at 75.0 minutes. Of 119 zones with 100 or more trips, 4 would move by more than 1 minute (at most 2.3).

**Reading.** Their times look like real rides. The wider spread at the short end fits with more of these trips starting outside Manhattan.

**Options considered:** keep all three; remove only those without a reversal partner (1,264); remove all three (6,421).

**Decision: keep all three.**

**How the choice developed.** Removing them would delete 5,157 records that rule 5 had chosen to keep. A second argument, that a boosting, bagging or neural network model would cope with odd records, was set aside: a model learns whatever it is given, and the choice of model belongs to a later stage.

**Reason.** How the money ended does not show that the time is wrong: compared with card trips from the same zone, hour and day type, their typical time differs by about 1.4 minutes or less. Also, 5,157 of the 6,421 are records kept under rule 5.

**Limit.** Some odd records may remain. The comparison did not hold the month the same.

---

## Flex fare trips

**Decided:** 2026-12-01

**Question.** Flex fare trips look about 6 to 7 minutes shorter than card trips. Can their times be trusted?

**Checks chosen.** Vendor and distance first, then the same time of day and pickup zone.

**Prediction.** Flex fare trips would come mostly from one vendor.

**What we saw** (vendor 6 has only 20 flex fare trips and is left out):

| Vendor | Payment | Trips | Median miles | Median minutes | Median mph |
|---|---|---|---|---|---|
| 1 | card | 46,847 | 17.0 | 52.4 | 19.9 |
| 1 | flex fare | 6,634 | 15.7 | 48.5 | 18.5 |
| 2 | card | 197,954 | 17.0 | 50.6 | 20.4 |
| 2 | flex fare | 32,049 | 17.4 | 43.7 | 22.3 |

**Result against the prediction.** Vendor 2 has 83% of flex fare trips, but it also has most card trips. As a share, flex fare is similar in both (12.4% and 13.9%), so it is not specific to one vendor.

**Fair comparison.** Each flex fare trip was compared with the median card time of its own group (30 or more card trips). A positive number means flex fare took longer.

| Held the same | Vendor | Flex trips matched | Minutes difference (95% range **†**) | Miles difference |
|---|---|---|---|---|
| vendor, zone, weekday or weekend, hour | 2 | 17,895 (56%) | +1.5 (1.3 to 1.6) | +0.09 |
| vendor, zone, weekday or weekend, hour | 1 | 2,266 (34%) | +1.8 (1.4 to 2.3) | −1.55 |
| vendor, zone, weekday or weekend, 6-hour block, month | 2 | 11,926 (37%) | 0.0 (−0.2 to 0.2) | +0.11 |
| vendor, zone, weekday or weekend, 6-hour block, month | 1 | 804 (12%) | +1.1 (0.1 to 1.9) | −1.40 |

**Reading.** The gap disappears: flex fare trips happen more in places and times where trips are quicker (a confounder). There is no sign that their times are wrong. Vendor 1 flex fare trips record about 1.5 fewer miles; the reason is unknown.

**Options considered:** keep; remove vendor 1 flex fare trips (6,634); remove all flex fare trips (38,703).

**Decision: keep.**

**Reason.** The gap disappears when flex fare and card trips are compared within the same vendor, zone, day type and time, so where and when they happen explains it.

**Limits.** Trips in quiet groups could not be matched. The second comparison also widened hours into 6-hour blocks.

---

## Rule 6: unknown and outside-city pickup zones

**Decided:** 2026-12-01

**Question.** Can a trip with no usable pickup area help answer the project's question?

**First view.** Little can be done, since the data itself is defective.

**What we saw †** (328,404 trips after rule 5):

| Pickup zone | Trips | Miles: 10th / median / 90th | Minutes: 10th / median / 90th |
|---|---|---|---|
| 264, unknown | 577 | 8.9 / 16.8 / 19.7 | 19.5 / 44.2 / 73.8 |
| 265, outside New York City | 166 | 4.5 / 10.7 / 31.5 | 10.2 / 23.9 / 68.2 |
| All known zones | 327,661 | 12.6 / 17.0 / 20.1 | 28.7 / 50.2 / 75.0 |

For zone 264 only the pickup area is missing. Zone 265 is not broken, but it is a label covering a huge area. In the draft time blocks it has only 3 to 29 trips per block, below the 30-trip minimum.

**Test set by the owner.** Keep zone 265 if its times vary less.

**Result †** (minutes; all times of day and months mixed):

| | Trips | Typical time | Spread (90th minus 10th percentile) | Buffer (safe minus typical) |
|---|---|---|---|---|
| 265 | 166 | 23.9 | 58.0 (95% range 43 to 63) | 44.3 (31 to 49) |
| Typical known zone (middle of 144) | | 43.4 | 35.1 | 19.8 |

Zone 265's spread and buffer are larger than in each of the 144 known zones with 30 or more trips. Against 70 zones of similar size (30 to 400 trips), whose middle spread is 22.9 and buffer 13.6, it is still larger.

**Options considered:** remove 264 and 265; remove 264 only.

**Decision: remove both.**

**Reason.** Zone 264 gives no pickup area. Zone 265 failed the test: its times vary more than in any known zone, so one answer for it would mean little.

**Result.** 743 trips removed (0.23%); 327,661 left.

**Limits.** No answer for riders starting outside the city. The spread comparison mixes all times and months, and zone 265 has only 166 trips.

---

## 1–4 January: days before congestion pricing

**Decided:** 2026-12-01

**Question.** Do the four days before congestion pricing began (5 January) belong in the data?

**First idea.** Compare their prices with other days. Because the project predicts trip time, time was made the main comparison and price a side check.

**What we saw** (each day against later January days of the same weekday; minutes):

| Day | Median / safe time | Later days: median | Later days: safe time |
|---|---|---|---|
| Wednesday 1 | 33.1 / 44.9 | 44.0 to 54.0 | 58.2 to 75.2 |
| Thursday 2 | 45.6 / 61.9 | 50.9 to 54.9 | 67.8 to 74.3 |
| Friday 3 | 46.4 / 64.1 | 47.8 to 52.3 | 63.2 to 69.3 |
| Saturday 4 | 36.6 / 50.5 | 34.8 to 39.1 | 47.7 to 56.9 |

The typical fare was 70 dollars on every day. The congestion fee appears on no trips before 5 January and on about 65% to 77% after.

**Effect of removing 1–4 January †** (3,660 trips): the yearly safe time moves from 75.02 to 75.15 minutes; January's from 63.8 to 64.6.

**Reading.** 1 and 2 January were quicker than later days. The holiday week and the missing charge happen together, so the cause cannot be separated.

**Options considered:** remove 1–4 January; keep them; remove only 1 January.

**How the choice developed.** Removing only 1 January was preferred as the most unusual day. That would have decided one holiday alone, against the rule that holidays are decided together.

**Decision: keep 2–4 January; decide 1 January with all holidays.**

**Reason.** Keeping those dates is unlikely to matter much.

**Limit.** Only four days in one year.

---

## Holidays

**Decided:** 2026-12-01

**Question.** How should holidays be treated? Holidays are decided together, with one rule.

**Dates.** The 11 US federal holidays of 2025 from the [official list](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/). All fell on weekdays.

**Test set before seeing results.** A holiday behaves differently from the same weekday nearby (4 weeks either side) if its median or safe time differs by more than 10 minutes. It was also compared with nearby weekends.

**What we saw** (327,661 trips, 9,300 on holidays; minutes, median / safe time):

| Holiday | Holiday | Same weekday nearby | Weekends nearby |
|---|---|---|---|
| New Year | 33.1 / 44.9 | 49.2 / 67.9 | 35.9 / 50.0 |
| Martin Luther King | 35.6 / 46.3 | 48.2 / 63.6 | 35.9 / 50.3 |
| Washington Birthday | 40.0 / 53.4 | 50.0 / 67.5 | 38.2 / 54.6 |
| Memorial Day | 35.2 / 50.7 | 53.9 / 79.1 | 45.8 / 66.5 |
| Juneteenth | 53.9 / 75.4 | 59.3 / 85.9 | 42.8 / 63.9 |
| Independence Day | 34.4 / 48.1 | 55.4 / 77.1 | 43.4 / 64.1 |
| Labor Day | 36.1 / 50.1 | 53.0 / 73.9 | 44.9 / 63.8 |
| Columbus Day | 39.7 / 53.1 | 55.2 / 78.5 | 45.1 / 63.6 |
| Veterans Day | 46.3 / 69.8 | 56.4 / 80.8 | 45.0 / 65.3 |
| Thanksgiving | 36.6 / 53.1 | 61.4 / 89.5 | 44.0 / 65.4 |
| Christmas | 32.1 / 44.2 | 61.8 / 89.2 | 43.7 / 66.2 |

**Result.** All 11 differ from the same weekday by more than 10 minutes on safe time (9 also on the median), and all are quicker. Only New Year, Martin Luther King, Washington Birthday and Veterans Day are within 10 minutes of weekends on both measures.

**Effect on all trips †** (median / safe time, minutes):

| Choice | Weekday | Weekend | Holiday |
|---|---|---|---|
| Counted by calendar day | 53.87 / 78.30 | 42.63 / 62.50 | |
| Counted as weekend | 54.57 / 78.68 | 42.10 / 62.20 | |
| Set apart | 54.57 / 78.68 | 42.63 / 62.50 | 37.71 / 57.88 |

**Options considered:** count holidays as weekend days; remove them; mark them as their own day type.

**Decision: mark them as their own day type.**

**Reason.** All 11 differ from a normal weekday and 7 differ from nearby weekends, so neither label fits. The mark is known before a trip, so a model can use it.

**Limits.**

- Holidays differ from each other: the combined holiday safe time is 57.9 minutes, but Juneteenth alone is 75.4.
- Most zones have too few holiday trips for the baseline table. What it answers on holidays is decided in `reports/05-baseline.md`: nothing.
- Each holiday happens once, in one year.
- Days around holidays are covered in the next section.

---

## Days around holidays

**Decided:** 2026-12-01

**Question.** Are the days near holidays different?

**Method.** Each day from 3 before to 3 after a holiday (63 days) was compared with ordinary days of the same weekday within 4 weeks. "Different" means the median or the safe time is more than 10 minutes away.

**Prediction.** A weekend nearby might make a difference.

**What we saw** (the ordinary-day column **†** shows how often chance crosses the same lines):

| Differs by | Days near holidays (63) | Ordinary days (291) |
|---|---|---|
| more than 10 minutes | 15 (24%) | 44 (15%) |
| of which quicker | 13 | 24 |
| of which slower | 2 | 20 |
| more than 15 minutes | 8 (13%) | 8 (3%) |
| more than 20 minutes | 3 (5%) | 3 (1%) |

Largest gaps in the safe time (minutes):

| Day | Gap |
|---|---|
| Friday after Thanksgiving | 31.4 quicker |
| Friday after Christmas | 29.6 quicker |
| Christmas Eve (Wednesday) | 24.3 quicker |
| Saturday after Independence Day | 19.5 quicker |
| Tuesday before Thanksgiving | 17.7 slower |
| Sunday after Thanksgiving | 15.5 slower |

The day after a holiday was quicker in typical time for 10 of 11 holidays and in safe time for 9. The Friday before Memorial Day was not unusual.

**Result against the prediction.** Partly: several weekend days differ, but so do weekdays.

**Reading.** A single day just past 10 minutes means little, because ordinary days cross that line 15% of the time. Large gaps are more common near holidays, mostly Thanksgiving and Christmas. Each date happens once.

**Options considered:** treat them as ordinary days; mark the Thanksgiving and Christmas periods now; treat them as ordinary in the table and give the model "days from the nearest holiday" as an input.

**Decision: the third option.** Try the input at the model stage and keep it only if it lowers the error on held-back 2025 data.

**How the choice developed.** Treating them as ordinary was favoured first, because there is little to learn from one occurrence of each date. The input was then chosen because the same position (such as the day after) repeats around many holidays within one year.

**Limits.**

- The same position falls on different weekdays for different holidays.
- One year may teach the model chance patterns.
- Thanksgiving and Christmas are not in the January to September 2026 test data.
- In the baseline table, times would be too short for the Tuesday before and Sunday after Thanksgiving 2025.

---

## Clock changes

**Decided:** 2026-12-01

**Question.** Do the clock changes of 9 March and 2 November 2025 distort durations? Durations are calculated from clock times.

**Prediction.** A trip across the spring change would look much longer. A November trip showing a negative time could not still be in the data.

**What we saw.** Eight remaining trips were on the road between 1:00 and 3:00 on those dates. One was clearly distorted: 01:42 to 03:10 on 9 March showed 88.4 minutes for 16.77 miles. A search of the raw data **†** found one more: 01:46 to 01:21 on 2 November showed −25.1 minutes for 17.20 miles, and rule 2 had removed it.

| Trip | Clock minutes | Corrected minutes | Speed after correction |
|---|---|---|---|
| 9 March | 88.4 | 28.4 | about 35 mph |
| 2 November | −25.1 | 34.9 | about 30 mph |

**Options considered:** remove the crossing trips; correct them; also remove autumn trips touching the repeated hour.

**Decision: correct them, before every other rule.**

**Reason.** The error is exactly one hour and its direction is known.

**Conditions.** Subtract 60 minutes if the trip starts before 2:00 on the spring date and ends at 3:00 or later. Add 60 minutes if it starts from 1:00 to 1:59 on the autumn date and ends earlier on the clock than it started. A zero duration is not changed.

**Limits.** An autumn trip whose clock duration stays above zero cannot be identified. The script needs the change dates of each year.

---

## Store-and-forward trips

**Decided:** 2026-12-01

**Question.** A flag of Y means the record was held in the taxi and sent later, because there was no connection. Can these trips be trusted?

**What we saw †** (327,662 trips):

| Flag | Trips | Median miles | Median minutes | 90th percentile (minutes) |
|---|---|---|---|---|
| N, sent normally | 288,088 | 17.0 | 51.0 | 75.7 |
| Y, sent later | 894 | 17.2 | 54.0 | 78.2 |
| missing (all flex fare) | 38,680 | 17.1 | 44.4 | 68.5 |

Compared with N trips from the same vendor, zone, weekday or weekend, and hour (668 of 894 matched), Y trips differ by +0.2 minutes (95% range −0.5 to 1.2). Removing them would move the safe time over all trips from 75.02 to 75.00.

**Reading.** The raw 3-minute gap comes from where and when these trips happened.

**Options considered:** keep them; remove them (894).

**Decision: keep.**

**Reason.** Being sent later does not make a record wrong, and their times match normal trips in a fair comparison.

---

## LaGuardia pickups

**Decided:** 2026-12-01

**Question.** Trips from LaGuardia to JFK are real but run between two airports. Should they stay?

**What we saw †** (minutes):

| Pickup | Trips | Miles (10th to 90th percentile) | Typical | Safe | Buffer |
|---|---|---|---|---|---|
| LaGuardia | 12,167 | 11.4 to 13.2 | 33.1 | 47.8 | 14.7 |
| Other Queens zones | 26,851 | 3.2 to 14.4 | 25.1 | 48.7 | 23.6 |
| Other boroughs | 288,644 | 15.6 to 20.3 | 52.6 | 76.5 | 23.9 |

Every draft time block has at least 222 LaGuardia trips. Including LaGuardia in the Queens borough answer makes its typical time about 3.6 minutes longer and its safe time 0.4 to 1.2 minutes shorter.

**Options considered:** keep as an ordinary area; keep but leave it out of the Queens fallback; remove.

**Decision: keep as an ordinary area, also in the fallback.**

**Reason.** A rider at LaGuardia really does travel to JFK, and the zone has enough trips.

**Limit.** Whether the Queens fallback is more accurate without LaGuardia is tested in "Checks on the rules": it is not.

---

## Effect of all cleaning rules

**Compared †:** trips after rule 1 only (349,192) against trips after every rule (327,662). Minutes.

| Step | Trips | Typical | Safe |
|---|---|---|---|
| After rule 1 only | 349,192 | 49.85 | 75.27 |
| Rule 2 | 346,098 | 50.07 | 75.37 |
| Rule 3, distance | 339,317 | 49.90 | 75.00 |
| Rule 3, fast | 339,159 | 49.92 | 75.00 |
| Rule 3, slow | 338,609 | 49.92 | 74.93 |
| Rule 3, tiny fare | 335,817 | 50.10 | 75.02 |
| Rule 4 | 335,750 | 50.10 | 75.00 |
| Rule 5 | 328,405 | 50.15 | 75.00 |
| Rule 6 | 327,662 | 50.17 | 75.02 |

| Safe time moved by more than | 1 minute | 5 minutes | 10 minutes |
|---|---|---|---|
| Zones (144 with 30+ trips) | 47 | 3 | 0 |
| Zone, day type and time block groups (840, holidays left out) | 76 | 4 | 1 |

The three zones moving more than 5 minutes are Cobble Hill (77.1 to 68.1), Springfield Gardens South (12.9 to 21.4) and Bay Ridge (70.3 to 62.1). Groups with 30 or more trips go from 892 to 840, and the share of trips in them from 97.2% to 97.0%.

**Reading.** Cleaning barely changes the overall figures. It matters in a few zones.

### With and without the high-fare trips

As promised when they were kept **†**:

| | Trips | Typical | Safe |
|---|---|---|---|
| All rules | 327,662 | 50.17 | 75.02 |
| Also without high-fare trips of 1 mile or more | 306,104 | 51.57 | 75.78 |

The safe time moves by more than 5 minutes in 12 of 140 zones, all in Queens, and in 22 of 759 groups.

| Zone | Trips: kept / without | Safe time: kept / without |
|---|---|---|
| Springfield Gardens South | 188 / 91 | 21.4 / 38.5 |
| Maspeth | 893 / 90 | 44.4 / 56.9 |
| Sunnyside | 5,679 / 1,435 | 55.5 / 65.5 |
| Middle Village | 427 / 40 | 41.3 / 51.2 |

**Reading.** This one choice changes some zone answers more than all the other rules. The evidence for keeping these trips compared the same zone only for 2 to 5 miles, so longer trips were not tested that way at this point. The next section tests them.

---

### Re-check of longer high-fare trips

**Question.** Is the gap still there for trips of 5 miles or more when zone, time and distance are the same? **†**

| Comparison (high fare minus ordinary) | Trips compared | Minutes (95% range) | Miles |
|---|---|---|---|
| Same zone, weekday or weekend, hour | 6,729 | −6.9 (−7.1 to −6.7) | −0.88 |
| Same zone, day type, 6-hour block, distance | 9,796 | −6.4 (−6.6 to −6.1) | −0.09 |
| The 12 affected zones, including distance | 5,750 | −8.7 (−8.9 to −8.4) | −0.07 |

88% of these high-fare trips use the agreed-price code and 81% start in Queens.

**Toll-road explanation tested.** Toll roads do seem faster: among ordinary trips, those with a toll were about 5 minutes quicker. But high-fare trips record a toll **less** often (21.7% against 68.1%), and the gap stays when toll status is also held the same (4.9 to 7.9 minutes overall, 6.0 to 10.6 in the 12 zones).

**Reading.** Recorded tolls do not explain the gap. Agreed-price trips might pay tolls without recording them, so routes cannot be ruled out entirely. The cause is not known.

---

### Decision: a cautious safe time (2026-12-01)

**Options considered:** keep the figures as they were and show both; remove high-fare trips of 1 mile or more (21,558); keep all rows and use the longer safe time, either only where the gap is over 5 minutes or in every group.

**How the choice developed.** The principle came first: arriving early is better than missing a flight. The choice between the two ways of applying it was then compared: a 5-minute cut-off ignores small gaps but needs defending, while always taking the longer figure needs no cut-off but raises some times by chance.

**Decision.** In each group, the safe time is the larger of the 90th percentile of all cleaned trips and the 90th percentile without high-fare trips of 1 mile or more, when the second rests on at least 30 trips. The typical time uses all cleaned trips. No rows are removed.

**Reason.** A few minutes early costs a rider far less than missing a flight.

**Limits.** It raises some safe times even when the gap is only chance, and the safe time may cover more than 9 trips in 10. That coverage is to be checked when the baseline is tested.

---

## The cleaning script, steps 1 and 2

**Written:** 2026-12-02. Draft by Claude. The choices below are the project owner's. Lines marked "Reading" are Claude's explanation and were not tested.

**What `src/clean.py` does so far.** It checks the files first, then reads the trips.

1. **Check (step 2).** For each of the 12 monthly files of 2025, and for each of the 6 columns the rules use, the script asks DuckDB to convert that column to the type the project expects. If DuckDB gives an error, the script writes down the file, the column and the first line of the error message.
2. **Read (step 1).** The script reads only the files that gave no error. It converts the 6 columns to the expected types and keeps the trips whose dropoff zone is JFK (zone 132).

**The 6 columns and their expected types.** The types come from the 2025 files, which store them as shown in the last column.

| Column | Used by | Expected type | Stored in the file as |
|---|---|---|---|
| `tpep_pickup_datetime` | rules 0, 2, 4, speed checks, holiday mark | TIMESTAMP | INT64, unit microseconds |
| `tpep_dropoff_datetime` | rules 0, 2, 4, speed checks | TIMESTAMP | INT64, unit microseconds |
| `PULocationID` | rules 1, 3, 6 | INTEGER | INT32 |
| `DOLocationID` | step 1 | INTEGER | INT32 |
| `trip_distance` | rule 3 (distance, speed, tiny-trip fare), high-fare mark | DOUBLE | DOUBLE |
| `fare_amount` | rule 3 (tiny-trip fare), rule 5, high-fare mark | DOUBLE | DOUBLE |

The list comes from reading rules 0 to 6 in this report. DuckDB treats capital letters in column names as the same letters, so `PULocationID` and `pulocationid` match.

**Decisions (2026-12-02).**

- **A file with a missing needed column, or a column that cannot be converted, is skipped. The script does not stop.** The file name, the column and the error are printed, and the report line shows files found, files used and files skipped. Reason: one bad month should not block the other eleven. Chosen over stopping at the first problem, and over asking the user at run time (a question would stop the script when nobody is there to answer, and two runs on the same data could give different results).
- **A needed column with a different stored type is converted with `CAST` (DuckDB's type conversion).** `CAST` stops with an error if one value cannot be converted, and the file is then skipped. Chosen over skipping at once, and over `TRY_CAST`, which turns a value it cannot convert into an empty value (NULL) without any message.
- **The conversion runs in SQL. The loop that decides which files are good runs in Python.**

**Evidence (2025, 12 files).** Four first check queries were run, then replaced by one loop (see "Limits").

| Check | Result |
|---|---|
| Rows listing a needed column (6 columns × 12 files) | 72 |
| Files with fewer than 6 needed columns | 0 |
| Needed columns stored with more than one type | 0 |
| Needed columns stored with a type different from the expected one | 0 |

Final script on 2025: files found 12, used 12, skipped 0; trips to JFK 457,400, the same as the earlier end-to-end run (result 43). Run time 1.3 seconds.

**Test with pretend problems.** `fare_amount` was expected to be a timestamp, and a column named `not_a_real_column` was added to the list. All 12 files were skipped. Each message named the column and the problem (for example: cannot convert DOUBLE to TIMESTAMP when casting from source column `fare_amount`; referenced column `not_a_real_column` not found). The script stopped with the message "no usable files". This shows the check can catch both kinds of problem.

**Why the check comes before the read.** Reading, not tested:

1. The read takes all files in one query and builds one table, `to_jfk`. A file with a missing column or a value that cannot be converted could make that query fail or leave empty values. What DuckDB does in that case was not tested.
2. After the table exists, a bad month is mixed in with 457,400 rows and cannot easily be taken out. Before the read, the file can simply be left out.
3. The read needs the list of good files, and the check produces it.

**Limits.**

- All 12 files of 2025 pass, so conversion was tested only with pretend failures. It has never run on a column that really needed converting.
- `CAST` catches a value that cannot be converted. It does not catch a conversion that works but gives wrong numbers.
- A skipped file is printed and also written to the cleaning log in step 7, as one row for each problem.
- The script reads only the 2025 file pattern. How it treats 2026 is not decided.
- The four first check queries were removed from the script, because the loop covers them. The counts in the evidence table come from them.

## The cleaning script, step 3: clock changes

**Written:** 2026-12-02. Draft by Claude. The choices below are the project owner's. Lines marked "Reading" are Claude's explanation and were not tested.

**What the script does.** It finds the two clock-change days of each year, then adds two columns to the table `to_jfk`. The recorded pickup and dropoff times are not changed.

| New column | Meaning |
|---|---|
| `clock_fix_minutes` | −60, +60 or 0 |
| `duration_minutes` | Dropoff minus pickup in minutes, plus `clock_fix_minutes` |

Every later rule uses `duration_minutes`.

**How the dates are found (Python).** The US rule is: the clocks change on the second Sunday of March and the first Sunday of November. The script applies this rule to each year that appears in the pickup times. For 2025 it gives 9 March and 2 November, which match the trips in the data. The rule is general knowledge, not checked against a source.

**How the correction is applied (SQL).** The conditions are the ones decided on 2026-12-01.

| Case | Conditions | Fix |
|---|---|---|
| Spring (clocks jump from 2:00 to 3:00) | Pickup on the change day, before 02:00; dropoff at 03:00 or later | −60 minutes |
| Autumn (clocks go back from 2:00 to 1:00) | Pickup on the change day from 01:00 to 01:59; dropoff earlier on the clock than the pickup | +60 minutes |
| Any other trip, including a zero duration | | 0 |

**Decision (2026-12-02): keep the recorded times and add new columns.** Chosen over changing the dropoff time. Reasons: the original values stay visible, and the correction can be counted and undone. Reading: changing the dropoff time could produce a time that did not exist on the clock, such as 02:10 on 9 March.

**Evidence (2025, before rule 1).** The table keeps 457,400 rows. Three trips are corrected:

| Pickup | Dropoff | Recorded minutes | Fix | Corrected minutes | Pickup zone |
|---|---|---|---|---|---|
| 2025-03-09 01:42:16 | 2025-03-09 03:10:41 | 88.4 | −60 | 28.4 | 68 |
| 2025-11-02 01:46:11 | 2025-11-02 01:21:03 | −25.1 | +60 | 34.9 | 230 |
| 2025-11-02 01:59:46 | 2025-11-02 01:06:00 | −53.8 | +60 | 6.2 | 132 (JFK) |

The third trip starts and ends at JFK, so rule 1 removes it. That is why the earlier count was 2: it counted the trips left after rule 1.

**Limits.**

- An autumn trip whose clock duration stays above zero cannot be identified, so it is not corrected.
- The script finds a year's dates from the pickup times. The table includes the year 2024, because one JFK to JFK trip has a pickup in 2024. This changes nothing.
- It was run on 2025 only. The 2026 dates come from the same rule and were not tested.

## The cleaning script, step 4: the rules

**Written:** 2026-12-02. Draft by Claude. The rules and their order are the project owner's, decided between 2026-11-25 and 2026-12-01. Lines marked "Reading" are Claude's explanation and were not tested.

**What the script does.** A list in the script holds the rules in order. Each entry has a name and a condition to **keep** a trip, written in SQL. A loop takes the rules one at a time, builds a new table that holds only the trips that pass (`after_rule_1`, `after_rule_2`, and so on), counts the rows, and stores the rule name, the rows removed and the rows left. Because each stage is its own table, any stage can be looked at again.

**Decision (2026-12-02): one new table per rule.** Chosen over deleting rows in place and over marking each row with the first rule it fails. Reason: if a count looks wrong, the table before and the table after a rule are both still there to compare. Limit: nine copies of a table of up to 457,400 rows; memory use was not measured.

**The conditions, written as what to keep.**

| Rule | Keep a trip if |
|---|---|
| 1 | `PULocationID <> 132` |
| 2 | `duration_minutes > 0` |
| 3, distance | no row in the zone distance table says the trip's distance is below the zone's minimum minus 0.5 mile |
| 3, fast | `trip_distance / (duration_minutes / 60.0) < 60` |
| 3, slow | `trip_distance / (duration_minutes / 60.0) >= 5` |
| 3, tiny-trip fare | `trip_distance >= 1` or `fare_amount <= 3.00 + 3.50 × trip_distance + 0.70 × duration_minutes + 0.70` |
| 4 | `duration_minutes < 180` |
| 5 | `fare_amount >= 0` |
| 6 | `PULocationID NOT IN (264, 265)` |

A removal rule that says "A and B" becomes "keep if not A, or not B" (this is how the tiny-trip fare check is written).

**The zone distance table (Python).** The distance of each zone to JFK comes from the TLC zone map in `data/raw/taxi_zones/`, read with `pyshp` and `shapely`, as decided on 2026-11-29. The script computes the shortest straight line between the outline of each zone and the outline of JFK in feet, and divides by 5,280 to get miles. This gives 263 zones. The borough summary matches the notebook (for example Queens: nearest 0.0, middle 4.1, farthest 8.9 miles). Zones 264 and 265 have no outline, so the distance check cannot judge them and keeps them. Rule 6 removes them later.

**Evidence (2025, all 12 files).**

| Rule | Removed | Left |
|---|---|---|
| Before the rules | | 457,400 |
| 1: starts and ends at JFK | 108,208 | 349,192 |
| 2: duration zero or less | 3,094 | 346,098 |
| 3: distance | 6,781 | 339,317 |
| 3: speed 60 mph or more | 158 | 339,159 |
| 3: speed below 5 mph | 550 | 338,609 |
| 3: tiny-trip fare | 2,792 | 335,817 |
| 4: 3 hours or more | 67 | 335,750 |
| 5: negative fare | 7,345 | 328,405 |
| 6: pickup zones 264 and 265 | 743 | **327,662** |

Every count equals the one from the earlier run in the exploration. The final number is the expected 327,662.

**Why the order matters (test).** The two zero-duration cases break the speed calculation. In the table after rule 1, 3,092 trips have a duration of exactly zero and 2 have a negative duration. Dividing by zero hours gives infinity in DuckDB, so a speed rule placed before rule 2 would remove those 3,092 trips, and rule 2 would find almost nothing. The same trips would leave the data, but the log would give the wrong reason.

**Limits.**

- A trip with an empty (NULL) value in a column used by a condition would be removed without being counted under its own reason. None occurred in 2025, because every count matches the exploration, but a later month could have one.
- The rules have been run on 2025 only.
- The rows removed are saved in step 7 (`cleaning_log_2025.parquet`). The rule loop itself keeps them in a Python list.
- The holiday mark and the high-fare mark are built in step 5, below.

## The cleaning script, step 5: marks

**Written:** 2026-12-02. Draft by Claude. The decisions behind the marks are the project owner's (holidays: 2026-12-01; high-fare trips: 2026-12-01). The names of the table and columns are Claude's proposal. Lines marked "Reading" are Claude's explanation and were not tested.

**What the script does.** It builds a new table, `clean_trips`, from the table left after rule 6. No row is removed. Three columns are added:

| Column | Meaning |
|---|---|
| `holiday_name` | The name of the US federal holiday on the pickup date, or empty |
| `day_type` | `holiday` if there is a holiday name; otherwise `weekend` for Saturday and Sunday; otherwise `weekday` |
| `high_fare` | True for a trip of 1 mile or more whose fare is more than 0.70 dollars above `3.00 + 3.50 × miles + 0.70 × minutes` |

The holiday check comes first in `day_type`, so a holiday on a weekday is called `holiday`, not `weekday`. The `high_fare` mark is the one the baseline table needs for the cautious safe time (decision 2026-12-01).

**How the holiday dates are found (Python).** For each year in the data the script lists the 11 federal holidays by rule:

| Holiday | Rule | 2025 date |
|---|---|---|
| New Year's Day | 1 January | 1 January |
| Martin Luther King Jr. Day | third Monday of January | 20 January |
| Washington's Birthday | third Monday of February | 17 February |
| Memorial Day | last Monday of May | 26 May |
| Juneteenth | 19 June | 19 June |
| Independence Day | 4 July | 4 July |
| Labor Day | first Monday of September | 1 September |
| Columbus Day | second Monday of October | 13 October |
| Veterans Day | 11 November | 11 November |
| Thanksgiving Day | fourth Thursday of November | 27 November |
| Christmas Day | 25 December | 25 December |

The rules are general knowledge. The 2025 dates were not checked against the official list (`opm.gov`), but they match the known 2025 calendar and the 9,300 holiday trips counted earlier.

**Evidence (2025).**

| Check | Result | Earlier result |
|---|---|---|
| Rows in `clean_trips` | 327,662 | 327,662 |
| Holiday dates | 11 | 11 |
| Trips by day type: weekday / weekend / holiday | 221,475 / 96,887 / 9,300 | 9,300 holiday trips |
| High-fare trips of 1 mile or more | 21,558 | 21,558 |
| Trips without them | 306,104 | 306,104 |

The three day types add up to 327,662. The holidays have between 511 trips (Thanksgiving) and 1,211 (Memorial Day).

**Why holidays have their own day type.** In 2025 all 11 holidays fell on weekdays, and all 11 differ from a normal weekday by more than 10 minutes in safe time. Seven of them also differ from nearby weekends by more than 10 minutes. For all trips the median and safe time (minutes) are 54.57 and 78.68 on weekdays, 42.63 and 62.50 on weekends, and 37.71 and 57.88 on holidays.

**Limits.**

- A fixed-date holiday that falls on a weekend is not moved to the day the government observes it. This did not happen in 2025. In 2026, 4 July is a Saturday, and the observed holiday is Friday 3 July. This limit is replaced by decision D2 (see "The cleaning script, handling 2026"): such a holiday is now marked on both days.
- Days around holidays are not marked. They are treated as ordinary days, as decided on 2026-12-01.
- What the baseline table answers on holidays is still open.
- A trip with an empty fare would give an empty `high_fare`. None occurred in 2025.

## The cleaning script, step 6: saved files

**Written:** 2026-12-02. Draft by Claude. The choice of files is the project owner's. Lines marked "Reading" are Claude's explanation and were not tested.

**What the script does.** It writes three Parquet files to `data/processed/`, creating the folder if it does not exist. A second run overwrites the files without an error. After each save the script reads the file back and counts its rows.

| File | One row is | Rows | Content |
|---|---|---|---|
| `trips_2025.parquet` | one trip to JFK that passed all rules | 327,662 | the table `clean_trips`: 27 columns (the 20 original columns, `filename`, `file_month`, `clock_fix_minutes`, `duration_minutes`, `holiday_name`, `day_type`, `high_fare`) |
| `zones.parquet` | one taxi zone | 265 | the TLC zone list, plus `min_miles_to_jfk` (the shortest straight-line distance to JFK from the zone map; empty for zones 264 and 265) |
| `dates_2025.parquet` | one day | 365 | day name, holiday name and day type for every day of 2025 |

**Decision (2026-12-02): save trips, zones and dates, as Parquet.** Chosen to match the output table in the brief. Parquet keeps each column's type (a timestamp stays a timestamp) and is smaller than a CSV file. The trips file is 8.2 MB. Chosen over saving trips only and over a trips file with fewer columns. Reading: Power BI Desktop has a Parquet connector; this was not tested.

**Evidence (2025).** Rows read back from the files: 327,662, 265 and 365, as expected. The pickup time is stored as a timestamp, the zone as an integer and `high_fare` as true or false. The zone text `N/A` (zone 264's service zone, and zone 265's borough) is kept as text and not read as a missing value, which avoids the problem pandas has with it.

**Limits.**

- The summary file comes from `src/summary.py`, and the cleaning log from step 7. Neither is saved yet.
- The "reporting area" column of the zones file in the brief is not built, because the reporting areas are not defined.
- `trips_2025.parquet` still holds the column `filename`, a Windows path such as `data\raw\yellow_tripdata_2025-01.parquet`.
- Step 6 prints the row counts. Step 7 compares the rows of `trips_2025.parquet` with the last table.

## The cleaning script, step 7: the log and the report

**Written:** 2026-12-02. Draft by Claude. The choice of log is the project owner's. Lines marked "Reading" are Claude's explanation and were not tested.

**What the script does.** It builds a cleaning log with one row for each rule and each month, saves it as `data/processed/cleaning_log_2025.parquet`, prints a report, and runs three checks.

| Column of the log | Meaning |
|---|---|
| `file_month` | The month of the file, for example 2025-01 |
| `rule_number`, `rule_name` | The rule, in the order it is applied |
| `rows_in`, `rows_removed`, `rows_out` | Trips before the rule, removed by it, and left after it, for that month |
| `note` | Empty for a rule; for a skipped file, the column and the error message |

A file skipped in step 2 is a row with the rule name "step 2, file skipped", empty counts and the problem in the note. This is how the skip is written to the log, as decided on 2026-12-02.

**Decision (2026-12-02): one row for each rule and each month.** Chosen over one row per rule for the whole year. Reason: it matches the output table in the brief, and a monthly log lets later monitoring compare months. Months where a rule removes every trip are kept, with zero rows left.

**The three checks.** The script stops with a message if one fails.

1. The monthly totals of each rule equal the counts the rule loop in step 4 produced.
2. Rows in minus the rows removed by all rules equal rows out.
3. `trips_2025.parquet` holds the same number of rows as the last table.

**Evidence (2025).**

| Item | Result |
|---|---|
| Rows in the log (12 months × 9 rules) | 108 |
| Rows read back from `cleaning_log_2025.parquet` | 108 |
| Files found / used / skipped | 12 / 12 / 0 |
| Rows in → rows out | 457,400 → 327,662 |
| Checks | all three passed |

The removed rows per rule, summed over the months, are 108,208; 3,094; 6,781; 158; 550; 2,792; 67; 7,345 and 743. January as an example: 30,938 trips in; rule 1 removes 7,596; 22,185 are left after rule 6.

**Test with a pretend skipped file.** A pretend problem with `fare_amount` in the July file became one row in the log, with the problem in the note. A quote inside the message did not break the code. The test was not saved.

**Limits.**

- The skipped-file row was tested only with a pretend skip, because no 2025 file is skipped.
- The checks compare numbers the script computes itself. They cannot show that a rule's condition is right.
- The summary file (`src/summary.py`) is not part of this script.

---

## The cleaning script, handling 2026

**Written:** 2026-12-02. Draft by Claude. The three decisions are the project owner's (2026-12-02). Lines marked "Reading" are Claude's explanation, not proven facts.

**Question.** The script was written for 2025. How should it treat 2026, which is the test data?

| Decision | Choice | Reason |
|---|---|---|
| D1. Which files | One year per run: `python src/clean.py 2026`. Without a year, 2025 is used. The output files carry the year in their names. | Training data (2025) and test data (2026) stay in separate files, so 2026 cannot be explored or tuned on by accident. Chosen over reading 2025 only for now, and over reading all years in one run. |
| D2. A holiday on a weekend | Mark both the calendar date and the day the government observes (the Friday before a Saturday holiday, the Monday after a Sunday holiday). | The data cannot tell which day matters, because all 11 holidays of 2025 fell on weekdays. Marking both covers both readings. Chosen over the calendar date only and over the observed day only. |
| D3. No tuning on test data | No rule, margin or threshold is changed after seeing 2026 results. | The 2026 score is a test of what was built on 2025. Changing a rule after looking at the score would make it measure how well the rules fit 2026. A 2026 problem is reported as a limitation. |

**Evidence.**

- **The May 2026 file** has the same 20 columns and types as the 2025 files, 4,090,836 rows, and the 6 needed columns convert with no failures. Only the schema and the conversion test were run; no trips were looked at.
- **Clock changes 2026** by the script's rule: 8 March and 1 November. Nothing to decide.
- **Holidays 2026** by the script's rule: only 4 July (a Saturday) falls on a weekend. With D2, Friday 3 July and Saturday 4 July are both `holiday`. Tested on dates for 2026 and 2027 (no trips read): in 2027, 19 June, 4 July and 25 December also get an extra day (18 June, 5 July and 24 December).
- **A bug found and fixed.** Step 1 wrote the month label as `2025-...`, so a 2026 file would have an empty month. The label now follows the year.
- **Tests on 2025:** `python src/clean.py 2025` and `python src/clean.py` give the same results as before (327,662 trips, 9,300 holiday trips, 21,558 high-fare trips, 11 holiday dates). The files are named `trips_2025.parquet`, `dates_2025.parquet` and `cleaning_log_2025.parquet`. The zone file `zones.parquet` is the same for every year, so it has no year. A year that is not four digits, or a year with no files, stops with a message.

**Limits.**

- 2026 has not been run through the script, on purpose (D3). The first run on 2026 will show whether anything else differs.
- The observed-day rule was tested on dates only, not on trips.
- Two days with one label (`holiday`) may behave differently, and the small group gets larger.
- Files from earlier runs without a year in the name (`trips.parquet`, `dates.parquet`, `cleaning_log.parquet`) were deleted from `data/processed/` on 2026-12-02. The folder now holds `trips_2025.parquet`, `dates_2025.parquet`, `cleaning_log_2025.parquet` and `zones.parquet`.

---

## Checks on the rules (`src/checks_cleaning.py`)

**Written:** 2026-12-02. Draft by Claude. The decision to keep all four rules as decided is the project owner's (2026-12-02). Lines marked "Reading" are Claude's explanation, not proven facts.

**What the script does.** `src/checks_cleaning.py` runs `src/clean.py` and then four checks on its tables. It changes no rule and no file in `data/processed/`.

### Check 1: other limits for the tiny-trip fare rule

**Question.** The rule removes a trip under 1 mile if its fare is more than 0.70 dollars above `3.00 + 3.50 × miles + 0.70 × minutes`. The 1 mile and the 0.70 dollars are judgement calls. Do the results change with other limits?

**Method.** The rule was applied with other limits to the table left after the slow-speed rule (338,609 trips), followed by rules 4, 5 and 6. For each variant the table gives the trips left, the typical and safe time over all trips, and how many of the 144 zones with 30+ trips change their safe time by more than 1 or 5 minutes compared with the current rule.

| Variant | Removed by the fare rule | Trips left | Typical | Safe | Zones moved over 1 / over 5 min | Largest move (minutes) |
|---|---|---|---|---|---|---|
| no fare rule | 0 | 330,447 | 49.98 | 74.92 | 2 / 1 | 8.8 (zone 219) |
| under 0.5 mile, allowance 0, 0.70 or 2 | 2,630 | 327,824 | 50.17 | 75.00 | 0 / 0 | 0.5 |
| **under 1 mile (current), allowance 0, 0.70 or 2** | **2,792** | **327,662** | **50.17** | **75.02** | 0 / 0 | 0.0 |
| under 2 miles, allowance 0 or 0.70 | 3,139 | 327,315 | 50.20 | 75.02 | 1 / 1 | 10.8 (zone 219) |
| under 2 miles, allowance 2 | 3,135 | 327,319 | 50.20 | 75.02 | 1 / 1 | 10.8 (zone 219) |

**Reading.** The 0.70 dollar allowance changes nothing in this data. The overall figures move by 0.1 minute at most. One zone, 219, is the only zone that reacts, and only to a limit of 2 miles or to no rule.

**Decision (2026-12-02): keep the rule as decided.**

**Limits.** No intervals on the zone moves. The other rules were held fixed.

### Check 2: how uncertain the typical and safe time are

**Question.** How uncertain are the typical and safe time over all trips, before and after cleaning, and is the shift from cleaning larger than that uncertainty?

**Method.** The bootstrap resamples whole days, with replacement, 1,000 times (365 days each time). Whole days are used, and not single trips, because trips on one day share the same traffic, so resampling trips would give intervals that are too narrow. Each resample is drawn from the 349,192 trips after rule 1, and the same days give the "after all rules" figures, so the shift is paired. The assumption is that days are independent of each other.

| | Typical (minutes) | Safe (minutes) | Trips |
|---|---|---|---|
| After rule 1 only | 49.85 (95% range 49.02 to 50.63) | 75.27 (74.10 to 76.40) | 349,192 |
| After all rules | 50.17 (49.33 to 50.93) | 75.02 (73.90 to 76.12) | 327,662 |
| Shift from cleaning | +0.32 (+0.28 to +0.35) | −0.25 (−0.32 to −0.18) | |

**Reading.** Each figure is uncertain by about 0.8 minute (typical) and 1.2 minutes (safe). Cleaning shifts them by about 0.3 minute, far less than that uncertainty. The paired ranges do not include zero, so the shift is real but small. Days in the same season or the same weekday are not fully independent, so the ranges may be a little off.

### Check 3: vendor 7 by zone and hour

**Question.** Rule 2 removes every vendor 7 trip. Does that leave any zone or group short of trips?

**What we saw** (349,192 trips after rule 1).

- Vendor 7 has 3,089 trips (0.9%), and every one has a duration of zero or less.
- By pickup hour, vendor 7's share of trips is between 0.21% and 2.72%, highest at hour 0.
- By zone (149 zones with 30+ trips), the highest shares are Rosedale 4.9% (41 trips), Meatpacking/West Village West 4.4% (3,227 trips) and Bellerose 3.3% (30 trips). No zone is above 10%. One zone, Bellerose, drops below 30 trips after rule 2 (30 to 29).
- By zone, weekday or weekend, and pickup hour: of 1,867 groups with 30+ trips, 5 fall below 30 after rule 2 (151 trips in total). In no group is vendor 7 over 20% of trips.

**Reading.** Removing vendor 7 does not leave any group short in a way that matters. Only trips were counted. The effect on the typical and safe time of each zone was not calculated.

**Decision (2026-12-02): keep rule 2 as decided.**

### Check 4: the Queens fallback with and without LaGuardia

**Question.** The Queens answer is used for Queens zones with too few trips of their own. Does it describe a zone better with LaGuardia included or left out?

**Method.** For each of the 35 Queens zones with 50+ trips (not counting LaGuardia itself; 18 zones with 200+ trips and 17 with 50 to 199), the zone's own median and 90th percentile were compared with the answer from all other Queens zones, once with LaGuardia and once without. The cleaned 2025 trips were pooled. The zone is the unit; the assumption is that zones are independent.

| | With LaGuardia | Without LaGuardia |
|---|---|---|
| Safe time: typical gap (minutes) | 11.4 | 11.0 |
| Safe time: zones off by over 10 minutes | 60.0% | 65.7% |
| Safe time: zones told too short by over 10 minutes | 8.6% | 14.3% |
| Typical time: zones off by over 10 minutes | 45.7% | 54.3% |
| Typical time: zones told too short by over 10 minutes | 8.6% | 22.9% |

Zone by zone, the gap with LaGuardia minus the gap without it is −0.32 minute for the safe time (95% range −0.44 to −0.19) and −0.10 for the typical time (−1.35 to +1.17). A negative number means the answer with LaGuardia is closer. The Queens trips number 39,018, of which 12,167 are from LaGuardia.

**Reading.** Nothing here supports taking LaGuardia out of the fallback. For the safe time, keeping it is slightly closer and fewer zones are told too short; for the typical time there is no clear difference. Both answers are poor for Queens: about 60% of zones are off by more than 10 minutes in the safe time. This matches the Queens limitation already in the brief.

**Decision (2026-12-02): keep LaGuardia in the fallback, as decided.**

**Limits.** Only 35 zones. The typical gaps have no intervals.

---

## Still open
- The cleaning script `src/clean.py` is finished for 2025. Steps 1 (read all 2025 files and keep trips ending at JFK, 457,400), 2 (check and convert the 6 needed columns, skip files that fail), 3 (correct clock changes, 3 trips), 4 (rules 1 to 6, 327,662 trips left), 5 (holiday and high-fare marks), 6 (saving three Parquet files) and 7 (cleaning log and checks) are done.
- Decide how the script treats 2026 data (holiday and clock-change dates differ by year).
- Have the project owner check this whole report; only the Rule 2 reason has been confirmed so far.
- Draw the two histograms (time and distance), and compare trips with each zone's usual distance.

---

## Later rules

No further cleaning rules are planned.
