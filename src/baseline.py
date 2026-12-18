"""The baseline table, built from a set of trips. Used by src/summary.py (the final table) and
src/score_baseline.py (the folds), so that both are built by the same code.

Decisions built in (all in project-brief.md):
- typical time: median by zone x day type x hour; falls back to zone x block, borough x block, city x block (minimum 30 trips)
- safe time: 90th percentile by zone x day type x block; falls back to borough x block, city x block (minimum 100 trips)
- cautious safe time: in each group, the larger of the 90th percentile of all trips and of the trips without
  high-fare trips (when those are 30 or more)
- guard: the safe time is the larger of the figure found and the zone's own block figure (30 or more trips)
- a 95% range (bootstrap) for each safe time, when asked for
"""

import numpy as np
import pandas as pd

TYPICAL_MIN = 30
SAFE_MIN = 100
OWN_MIN = 30
HIGH_FARE_MIN = 30
QUANTILE = 0.9
RESAMPLES = 200

blocks = {
    "weekday": [(0, 4), (5, 6), (7, 11), (12, 13), (14, 17), (18, 19), (20, 23)],
    "weekend": [(0, 9), (10, 11), (12, 17), (18, 20), (21, 23)],
}

hours = pd.DataFrame({"hour": range(24)})
day_types = pd.DataFrame({"day_type": ["weekday", "weekend"]})


def block_label(day_type, hour):
    for start, end in blocks[day_type]:
        if start <= hour <= end:
            return f"{start:02d}-{end:02d}"
    raise ValueError(f"hour must be between 0 and 23, not {hour}")


def make_table(data, keys):
    """For each group: trips, median, and the cautious 90th percentile."""
    grouped = data.groupby(keys)["duration_minutes"]
    table = pd.DataFrame({
        "n": grouped.size(),
        "median": grouped.median(),
        "p90_all": grouped.quantile(QUANTILE),
    })
    ordinary = data[~data["high_fare"]].groupby(keys)["duration_minutes"]
    second = pd.DataFrame({"n_ordinary": ordinary.size(), "p90_ordinary": ordinary.quantile(QUANTILE)})
    table = table.join(second)
    use_second = (table["n_ordinary"] >= HIGH_FARE_MIN) & (table["p90_ordinary"] > table["p90_all"])
    table["p90"] = np.where(use_second, table["p90_ordinary"], table["p90_all"])
    return table.reset_index()


def quantile_per_row(matrix, q):
    """The q-quantile of each row of a matrix, ignoring empty (NaN) values."""
    ordered = np.sort(matrix, axis=1)
    counts = (~np.isnan(ordered)).sum(axis=1)
    position = q * (counts - 1)
    low = np.floor(position).astype(int)
    high = np.ceil(position).astype(int)
    rows = np.arange(len(ordered))
    fraction = position - low
    return ordered[rows, low] * (1 - fraction) + ordered[rows, high] * fraction


def safe_range(values, high_fare, rng):
    """95% range of the cautious safe time of one group, from resampling its trips."""
    count = len(values)
    picks = rng.integers(0, count, (RESAMPLES, count))
    sample = values[picks]
    result = quantile_per_row(sample, QUANTILE)
    if (~high_fare).sum() >= HIGH_FARE_MIN:
        without_high = np.where(high_fare[picks], np.nan, sample)
        result = np.fmax(result, quantile_per_row(without_high, QUANTILE))
    return np.percentile(result, [2.5, 97.5])


def add_ranges(table, data, keys, rng, with_ranges):
    if not with_ranges:
        table["low"], table["high"] = np.nan, np.nan
        return table
    lows, highs = [], []
    groups = {key: group for key, group in data.groupby(keys)}
    for row in table[keys].itertuples(index=False, name=None):
        group = groups[row if len(keys) > 1 else row[0]]
        if len(group) >= OWN_MIN:
            low, high = safe_range(group["duration_minutes"].to_numpy(), group["high_fare"].to_numpy(), rng)
        else:
            low, high = np.nan, np.nan
        lows.append(low)
        highs.append(high)
    table["low"], table["high"] = lows, highs
    return table


def walk_down(grid, candidates, value_columns, minimum):
    """Each row of the grid takes the first table that has enough trips; the last table is the last resort."""
    values = {column: pd.Series(np.nan, index=grid.index) for column in value_columns}
    trips_used = pd.Series(np.nan, index=grid.index)
    level = pd.Series("", index=grid.index)
    open_rows = pd.Series(True, index=grid.index)
    for number, (label, table, keys) in enumerate(candidates):
        merged = grid[keys].merge(table[keys + ["n"] + value_columns], on=keys, how="left")
        merged.index = grid.index
        is_last = number == len(candidates) - 1
        usable = open_rows & merged["n"].notna() & ((merged["n"] >= minimum) | is_last)
        for column in value_columns:
            values[column][usable] = merged.loc[usable, column]
        trips_used[usable] = merged.loc[usable, "n"]
        level[usable] = label
        open_rows &= ~usable
    return values, trips_used, level


def build_table(data, zones, period, rng=None, with_ranges=True):
    """The baseline table of one period: one row for each zone, day type and hour.
    data: trips with the columns zone, borough, day_type, hour, block, high_fare, duration_minutes."""
    hour_zone = make_table(data, ["zone", "day_type", "hour"])
    block_zone = add_ranges(make_table(data, ["zone", "day_type", "block"]), data, ["zone", "day_type", "block"], rng, with_ranges)
    block_borough = add_ranges(make_table(data, ["borough", "day_type", "block"]), data, ["borough", "day_type", "block"], rng, with_ranges)
    block_city = add_ranges(make_table(data, ["day_type", "block"]), data, ["day_type", "block"], rng, with_ranges)

    grid = zones.merge(day_types, how="cross").merge(hours, how="cross")
    grid["block"] = [block_label(d, h) for d, h in zip(grid["day_type"], grid["hour"])]
    grid.insert(0, "period", period)

    typical, typical_trips, typical_level = walk_down(
        grid,
        [("zone x hour", hour_zone, ["zone", "day_type", "hour"]),
         ("zone x block", block_zone, ["zone", "day_type", "block"]),
         ("borough x block", block_borough, ["borough", "day_type", "block"]),
         ("city x block", block_city, ["day_type", "block"])],
        ["median"], TYPICAL_MIN)

    safe, safe_trips, safe_level = walk_down(
        grid,
        [("zone x block", block_zone, ["zone", "day_type", "block"]),
         ("borough x block", block_borough, ["borough", "day_type", "block"]),
         ("city x block", block_city, ["day_type", "block"])],
        ["p90", "low", "high"], SAFE_MIN)

    # guard: never below the zone's own block figure (30 or more trips)
    own = grid[["zone", "day_type", "block"]].merge(
        block_zone.rename(columns={"n": "own_n", "p90": "own_p90", "low": "own_low", "high": "own_high"})
        [["zone", "day_type", "block", "own_n", "own_p90", "own_low", "own_high"]],
        on=["zone", "day_type", "block"], how="left")
    own.index = grid.index
    use_own = (own["own_n"] >= OWN_MIN) & (own["own_p90"] > safe["p90"])
    safe["p90"][use_own] = own.loc[use_own, "own_p90"]
    safe["low"][use_own] = own.loc[use_own, "own_low"]
    safe["high"][use_own] = own.loc[use_own, "own_high"]
    safe_trips[use_own] = own.loc[use_own, "own_n"]
    safe_level[use_own] = "zone x block (guard)"

    grid["typical_minutes"] = typical["median"]
    grid["typical_trips"] = typical_trips
    grid["typical_level"] = typical_level
    grid["safe_minutes"] = safe["p90"]
    grid["safe_low"] = safe["low"]
    grid["safe_high"] = safe["high"]
    grid["safe_trips"] = safe_trips
    grid["safe_level"] = safe_level
    grid["guard_applied"] = use_own
    return grid
