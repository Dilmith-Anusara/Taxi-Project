# Stage 3: Looking at the data

**Status:** finished (2026-11-25).
**Last updated:** 2026-11-29

*Draft written by Claude from the project record and the notebook, not yet checked by the project owner. Decisions are the owner's. Lines marked "Reading" are interpretations, not proven facts.*

## How to read this file

- All code is in `notebooks/01_first_look.ipynb`.
- These are **exploration results**, not final numbers. Final numbers must come from scripts in `src/`.
- No intervals (how uncertain a number is) have been calculated.
- The temporary filters used here are not cleaning rules. The rules are in `04-clean.md`.
- Numbers marked **†** were calculated by Claude outside the notebook.
- On 2026-11-29 the results in sections 2, 3, 5, 6 and 7 were rechecked against the raw data or the saved notebook output. Two earlier errors were corrected (sections 2 and 7).
- Plots are in the notebook. None are saved to `figures/` yet.

---

## 1. Which zone is JFK?

**What we saw.** Zone 132, "JFK Airport", in Queens.

## 2. What do trips to JFK look like in May 2025?

**Why May.** It is training data and contains a holiday (Memorial Day, 26 May), so holiday effects show up early. It is also the busiest month of 2025, so it is less typical than a quiet month.

**What we saw.**

| Measure | Result |
|---|---|
| Trips ending at JFK | 48,292 (about 1.05% of the month's 4,591,845) |
| Of those, also starting at JFK | 10,447 (21.6%) |
| Different pickup zones | 198 |
| Share of trips from the 20 busiest zones | 69.8% |
| How many of those 20 are in Manhattan **†** | 17 (the others: JFK, LaGuardia Airport, South Ozone Park) |

The busiest pickup zones were JFK itself (10,447), Times Square/Theatre District (3,641), Midtown Center (2,335), Midtown North (1,693) and LaGuardia Airport (1,556).

**Decision (2026-11-05).** Leave trips from JFK to JFK out of the counts while looking.

## 3. How does trip time change through the day? (May 2025)

**Expected beforehand.** Office travel hours would be the slow ones.

**What was counted.** 37,475 trips: May, ending at JFK, not starting there, duration above zero. "Weekend" means Saturday and Sunday.

| Day type and hour | Trips | Median (min) | 90th percentile (min) |
|---|---|---|---|
| Weekday 03:00 | 241 | 28.9 | 37.8 |
| Weekday 08:00 | 1,025 | 51.8 | 67.6 |
| Weekday 11:00 | 1,360 | 50.1 | 65.8 |
| Weekday 15:00 | 2,462 | 75.6 | 96.6 |
| Weekday 19:00 | 778 | 47.8 | 64.2 |
| Weekend 03:00 | 117 | 29.2 | 37.4 |
| Weekend 15:00 | 1,105 | 56.6 | 74.7 |

**What was observed.** On weekdays, times rise through the morning, peak in the mid-afternoon and then fall until midnight. The busy period runs from about 06:00 to 16:00 or 17:00. Weekends are somewhat busy around midday.

**Compared with the expectation.** Slow times are not limited to the morning office journey. The slowest weekday hours were 15:00 and 16:00.

**Limit.** Weekend hours 00:00 to 02:00 have fewer than 30 trips each. The 01:00 safe time of 191 minutes rests on only 16 trips.

**Draft time blocks** (chosen from May, cut points not tested):

- Weekday: 00–04, 05–06, 07–11, 12–13, 14–17, 18–19, 20–23
- Weekend: 00–09, 10–11, 12–17, 18–20, 21–23

## 4. Is the data usable across all of 2025?

**Column check.** The four needed columns are in all 12 files, each with one storage type.

**Records set aside.** Among trips to JFK that did not start there:

| | Trips |
|---|---|
| All | 349,192 |
| Zero or negative duration | 3,095 |
| Pickup date outside the file's month | 0 |
| Kept | 346,097 |

The share set aside was 0.01% in January and about 1% from May to December. Almost all were from vendor 7, one of the companies that supplies the records. This became cleaning rule 2.

## 5. Do other months behave like May?

**Concern.** Time blocks chosen from May might only fit May. A month with natural disasters or many holidays might differ.

**Decisions (2026-11-25), made before seeing the plots.**

- Draw one line chart per month with a reference line, because lines are easy to read.
- Typical time: a month differs if its median is more than 10 minutes from May (groups of 30 or more trips).
- Safe time: a month differs if its 90th percentile is more than 10 minutes away (groups of 50 or more trips). Compare with May and also with the "middle month", the middle value of the 12 monthly results.

A "group" here is one month, day type and hour. There are 576, covering 346,097 trips.

| Check | Groups outside | Faster | Slower | Months with most |
|---|---|---|---|---|
| Median against May **†** | 25 of 476 | 25 | 0 | January 14, February 8 |
| Median against middle month **†** | 3 of 523 | 3 | 0 | January 3 |
| Safe time against May | 63 of 451 | 56 | 7 | January 18, February 15 |
| Safe time against middle month | 33 of 495 | 25 | 8 | January 15, February 8 |

**Shape through the day.**

- The slowest weekday hour was 15:00 or 16:00 in every month.
- The slowest weekend hour fell between 14:00 and 17:00 in every month.
- Weekend safe times fit less well: July was nearly flat from 11:00 to 15:00, and November peaked at 17:00.
- At weekday 15:00 the median was 57.8 minutes in January and 75.6 in May.

**Reading.** May is one of the slower months. January and February are faster. The weekday pattern holds across the year; the weekend pattern holds only roughly. The safe time varies more between months than the typical time.

**Limits.** The comparison added against the middle month for the median was chosen after seeing the plot. These checks are rules of thumb, not statistical tests. Only one year is available.

## 6. Is January faster only because riders start from different places?

**What we did.** Compared the **same** 10 busiest zones in each month, on weekdays from 14:00 to 16:59. Each zone and month had 81 to 662 trips.

January compared with May, in minutes (negative means January was faster):

| Zone | Median | Safe time |
|---|---|---|
| Clinton East | −20.5 | −24.2 |
| LaGuardia Airport | −6.1 | −16.0 |
| Midtown Center | −16.4 | −23.3 |
| Midtown East | −16.8 | −22.8 |
| Midtown North | −15.0 | −20.3 |
| Midtown South | −17.9 | −23.1 |
| Murray Hill | −16.1 | −21.6 |
| Times Square/Theatre District | −17.7 | −25.0 |
| UN/Turtle Bay South | −17.6 | −19.4 |
| Upper East Side North | −19.2 | −29.0 |

Against the middle month, January's median was more than 10 minutes faster in 9 zones (five of them by less than 11 minutes), and its safe time in all 10.

**Reading.** January is faster even from the same zones, so a change in pickup places does not explain it in these zones.

**Not explained.** The cause is unknown. Weather, holidays, traffic and the start of congestion pricing were not separated.

## 7. Do the groups have enough trips?

A **group** is a pickup zone, day type and time block. **Coverage** is the share of trips that fall in a group large enough to report.

**Concern.** Putting all months together might give the same time for months with very different conditions.

| How months are handled | Groups | Coverage at 30+ trips | at 50+ | at 100+ |
|---|---|---|---|---|
| All together | 2,202 | 97.2% | 95.3% | 91.4% |
| January–February separate from the rest | 3,595 | 95.3% | 92.4% | 86.2% |
| Each month separate | 16,224 | 75.7% | 63.3% | 41.0% |

Group counts include only combinations that have at least one trip.

**Reading.** Separating every month leaves many trips without a reportable group. How to handle months is **still open**.

*Correction on 2026-11-29: the project record had said 81 to 657 trips in section 6 and 18 Manhattan zones in section 2. The data gives 81 to 662 and 17.*

## 8. What can be shown when a zone has too few trips?

**Idea.** Use the answer for the whole borough instead (a "fallback").

With a minimum of 50 trips, the share of trips that get **some** answer:

| How months are handled | Zone only | With fallback |
|---|---|---|
| All together | 95.3% | 99.8% |
| January–February separate | 92.4% | 99.8% |
| Each month separate | 63.3% | 99.1% |

**Is the borough answer accurate?** Tested on 350 zone groups with 50 to 199 trips, all months together. "Too short" matters because a rider who is told too little time could miss a flight.

| Measure, borough (groups) | Typical gap (min) | Off by over 10 min | Too short by over 10 min |
|---|---|---|---|
| Median, Manhattan (222) | 3.2 | 4.1% | 1.8% |
| Median, Brooklyn (55) | 4.3 | 12.7% | 3.6% |
| Median, Queens (73) | 8.1 | 39.7% | 6.8% |
| Safe time, Manhattan (222) | 3.5 | 6.3% | 1.4% |
| Safe time, Brooklyn (55) | 4.3 | 20.0% | 3.6% |
| Safe time, Queens (73) | 11.8 | 57.5% | 1.4% |

Two other versions were compared: the borough without the tested zone, and only the small zones combined. Neither was clearly better. Combining only the small zones gave too-short typical times more often in all three boroughs.

**How often is it needed?** Brooklyn 55.8% of its trips, Queens 11.6%, Manhattan 1.4%.

## 9. Why does the borough answer fit Queens badly?

Queens zones on weekdays from 14:00 to 17:59 (22 zones with 50 or more trips), grouped by their usual distance. Springfield Gardens South is left out of the first row because its records look wrong.

| Usual distance | Zones | Median (min) | Safe time (min) |
|---|---|---|---|
| Under 6 miles | 8 | 4.7 to 18.8 | 10.3 to 27.9 |
| 6 to 10 miles | 5 | 25.8 to 38.2 | 36.1 to 48.7 |
| Over 10 miles | 8 | 37.1 to 55.8 | 50.1 to 73.2 |

**Reading.** Queens holds both near and far zones, so one number for the borough suits few of them.

**Decisions (2026-11-25).** Use the whole borough as the fallback, including Queens for now. Queens fallback trips are about 1.5% of all trips here. Try distance as an input at the model stage, and state this as a limit.

---

## Data problems found

These led to the cleaning stage:

- Many trips start and end at JFK.
- Records with negative amounts that reverse an earlier charge.
- Trips under a minute or a fraction of a mile.
- Unknown pickup zones (264 and 265).
- Trips with zero duration, nearly all from vendor 7.
- Springfield Gardens South: 119 trips with a median of 0.1 miles and 0.4 minutes.
- Night hours with very few trips.
- Holidays counted as ordinary weekdays, and clock-change dates not yet handled.
- The text `N/A` in the zone file is read as missing by the Python table library (pandas) unless told otherwise, which silently drops those trips from summaries.

## Still to tidy

- Add explanation cells to the notebook.
- Run the whole notebook from a fresh start to confirm it works.
- Add the code for the median check against the middle month.
- Save the plots to `figures/`.
- Test the time block cut points and add intervals.
