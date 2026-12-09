# Stage 1: The question

**Status:** decided. Some related choices are still open.
**Last updated:** 2026-11-29

*Draft written by Claude from the project record (`project-brief.md`), not yet checked by the project owner. Decisions are the owner's.*

## The question

> From each pickup area, at each time of day, how long does a yellow taxi usually take to reach JFK, and how much longer should a rider allow to arrive on time nine times out of ten?

**Who would use the answer:** a rider planning a trip to the airport, or a travel app showing a "leave by" time.

## Why two numbers

An average hides the bad trips, and the bad trips are the ones that make someone miss a flight. So the project reports a usual time, a safer time and the gap between them. That gap is the main result.

| Term | Meaning |
|---|---|
| Duration | Dropoff time minus pickup time, in minutes |
| Typical time | The median duration: half the trips are quicker, half are slower |
| Safe time | The 90th percentile: nine trips in ten are this quick or quicker |
| Buffer | Safe time minus typical time |

The 90th percentile is a **chosen** level. It accepts being late one trip in ten.

## Smaller questions, in order

1. What is the typical time for each pickup area and time of day?
2. What is the safe time for the same groups?
3. Where and when is the buffer largest?
4. Optional: is the uncertainty driven by the hour, the day or the route?
5. Do the typical time and the buffer change by month?

## Project goal

**Target role (2026-11-23): data scientist with data engineering skills.** The project shows careful analysis and modelling, plus a reliable data pipeline.

| Part | What it will be |
|---|---|
| Baseline | A table of medians and 90th percentiles for each group. Every model must be compared with it |
| Model | Predicts the typical and safe time using only what is known before the trip |
| Pipeline | One repeatable path from raw files to a trained model, with data checks and tests |
| Serving | One simple, minimal service that returns the two times |
| Monitoring | Checking new months for data problems and for changes in trip times and accuracy |

## Decisions and reasons

| Date | Decision | Reason |
|---|---|---|
| Start of project | Answer a rider's question, not a driver's | The data has no driver ID, no waiting time between fares, no costs and no cash tips, so driver earnings cannot be measured |
| 2026-10-21 | Change from an analysis project to a machine learning project on the same data | Experience wanted for a portfolio. The question and data already existed |
| 2026-10-21 | The analysis table becomes the baseline | Without a simple baseline there is no way to show what a model adds |
| 2026-10-21 | Free and open-source tools only | Personal project with no budget |
| 2026-10-31 | Learn when to use SQL and when to use Python | A learning goal of the project |
| 2026-11-23 | Give analysis, modelling and pipeline full depth; keep serving small | Matches the target role |

## Still open

- How many trips a group needs before its numbers are reported (30 for now).
- How to treat holidays.
- Whether months are handled together or separately.

## Limits of the question

- Only completed yellow taxi trips are included.
- Duration is meter time from pickup to dropoff, not time from door to gate.
- No answer is given for trips that start at JFK (see cleaning rule 1).
