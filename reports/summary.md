# How long should you allow for a taxi to JFK?

**One-page summary.** The method and all results are in the [full write-up](write-up.md).

**On a weekday afternoon from Manhattan, allow about 90 minutes in the taxi, not the usual 70.** Before 5:00 on a weekday the trip is much shorter, and 45 minutes is enough for about 9 trips in 10.

The usual time gets you there on an average day. It is the slower days that make people miss flights. This project therefore predicts two times for each pickup area, hour and type of day:

- the **typical time**: half of trips are quicker, half are slower;
- the **safe time**: long enough for about 9 trips in 10.

![Typical and safe taxi time from Manhattan to JFK by pickup hour](../figures/typical-and-safe-time-by-hour.png)

## Can you trust the safe time?

Mostly, and less in spring. The model learned from 2025 and was then tested once on 170,085 trips from March to September 2026 that it had never seen.

- **87.6% of trips finished within the safe time**, just under the 90% goal (likely range 85.9% to 89.2%).
- When a trip ran over, half the time it was by about 5 minutes or less.
- **April to June 2026 were worse**, with May lowest at 77%. The data does not show why.

## What to do with this

| If you are | Do this |
|---|---|
| Leaving Manhattan on a weekday, pickup 15:00 to 18:59 | Allow about 90 minutes in the taxi. That covered 88% of 26,175 real trips |
| Leaving Manhattan on a weekend, same hours | Allow about 70 minutes. That covered 88% of 11,695 trips |
| Leaving Manhattan on a weekday before 5:00 | Allow about 45 minutes. That covered 90% of 5,875 trips. The model's own safe time, 39 minutes on average, is too short here |
| Building a "leave by" feature | Use the model where trips are few, such as Brooklyn and Queens. In Manhattan a simple table of past trips is about as accurate |

## What it does not cover

The time runs from pickup to dropoff. It leaves out waiting for a taxi, and check-in and security. There is no answer for public holidays. The figures come from completed yellow taxi trips only.
