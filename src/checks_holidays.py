"""What should the baseline table answer on a holiday? (stage 5)
Run from the repo root: python src/checks_holidays.py

Test: the four holidays of October to December 2025 (Columbus Day, Veterans Day, Thanksgiving, Christmas).
Options for a holiday trip:
  1. answer it from the weekday table
  2. answer it from the weekend table
  3. answer it from a table of earlier holidays only (March-September holidays, weekend time blocks)
  4. the same, using all earlier holidays (January-September)
The weekday and weekend tables are built from March to September 2025 (the March-December period).
Layout as decided: typical time by zone x hour (then block, borough, city), minimum 30 trips;
safe time by zone x block (then borough, city), minimum 100 trips, with the guard rule.
Only four test days, so results are shown for each holiday and no range is given. Changes nothing.
"""

import duckdb
import numpy as np
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

QUANTILE = 0.9
TYPICAL_MIN = 30
SAFE_MIN = 100
GUARD_MIN = 30

blocks = {
    "weekday": [(0, 4), (5, 6), (7, 11), (12, 13), (14, 17), (18, 19), (20, 23)],
    "weekend": [(0, 9), (10, 11), (12, 17), (18, 20), (21, 23)],
}
blocks["holiday"] = blocks["weekend"]


def block_label(daykey, hour):
    for start, end in blocks[daykey]:
        if start <= hour <= end:
            return f"{start:02d}-{end:02d}"


con = duckdb.connect()
trips = con.sql("""
  SELECT month(t.tpep_pickup_datetime) AS month,
    CAST(t.tpep_pickup_datetime AS DATE) AS day,
    hour(t.tpep_pickup_datetime) AS hour,
    t.PULocationID AS zone,
    z.Borough AS borough,
    t.day_type,
    t.holiday_name,
    t.duration_minutes
  FROM read_parquet('data/processed/trips_2025.parquet') AS t
  JOIN read_parquet('data/processed/zones.parquet') AS z
    ON z.LocationID = t.PULocationID
""").df()

holiday_trips = trips[trips["day_type"] == "holiday"]
print("holiday trips in 2025:", len(holiday_trips), "| holiday days:", holiday_trips["day"].nunique())
print(holiday_trips.groupby("holiday_name")["duration_minutes"].agg(["count", "median"]).round(1).to_string())


def with_key(frame, daykey=None):
    frame = frame.copy()
    frame["daykey"] = frame["day_type"] if daykey is None else daykey
    frame["block"] = [block_label(k, h) for k, h in zip(frame["daykey"], frame["hour"])]
    return frame


regular_train = with_key(trips[(trips["day_type"].isin(["weekday", "weekend"])) & (trips["month"] >= 3) & (trips["month"] <= 9)])
holiday_train_period = with_key(holiday_trips[(holiday_trips["month"] >= 3) & (holiday_trips["month"] <= 9)])
holiday_train_all = with_key(holiday_trips[holiday_trips["month"] <= 9])
holiday_test = holiday_trips[holiday_trips["month"] >= 10]

typical_levels = [["zone", "daykey", "hour"], ["zone", "daykey", "block"], ["borough", "daykey", "block"], ["daykey", "block"]]
safe_levels = [["zone", "daykey", "block"], ["borough", "daykey", "block"], ["daykey", "block"]]


def make_table(train, keys):
    grouped = train.groupby(keys)["duration_minutes"]
    return pd.DataFrame({"n": grouped.size(), "median": grouped.median(), "p90": grouped.quantile(QUANTILE)}).reset_index()


def answer_levels(train, test, levels, column, min_trips, last_resort):
    result = pd.Series(np.nan, index=test.index)
    used_own = pd.Series(False, index=test.index)
    for number, keys in enumerate(levels):
        merged = test[keys].merge(make_table(train, keys), on=keys, how="left")
        merged.index = test.index
        usable = result.isna() & (merged["n"] >= min_trips)
        result[usable] = merged.loc[usable, column]
        if number == 0:
            used_own[usable] = True
    nothing = result.isna()
    result[nothing] = last_resort
    return result, used_own, nothing


def answers(train, test):
    typical, _, _ = answer_levels(train, test, typical_levels, "median", TYPICAL_MIN, train["duration_minutes"].median())
    safe_plain, _, nothing = answer_levels(train, test, safe_levels, "p90", SAFE_MIN, train["duration_minutes"].quantile(QUANTILE))
    zone_own, own_flag, _ = answer_levels(train, test, safe_levels[:1], "p90", GUARD_MIN, np.nan)
    zone_own = zone_own.where(own_flag)
    safe = np.fmax(safe_plain, zone_own)
    return typical, safe, nothing


def score(test, typical, safe):
    actual = test["duration_minutes"]
    gap = actual - safe
    return {
        "typical error": (actual - typical).abs().mean(),
        "within safe %": 100 * (actual <= safe).mean(),
        "pinball": np.where(gap >= 0, QUANTILE * gap, (1 - QUANTILE) * (-gap)).mean(),
        "average safe": safe.mean(),
    }


# ---------------------------------------------------------------- 1
print()
print("=" * 78)
print("1. HOW BIG ARE THE HOLIDAY GROUPS? (holiday trips, weekend time blocks)")
print("=" * 78)
for label, frame in (("March to September holidays", holiday_train_period), ("January to September holidays", holiday_train_all)):
    print(label, "-", len(frame), "trips on", frame["day"].nunique(), "days")
    for name, keys in (("zone x block", ["zone", "daykey", "block"]), ("borough x block", ["borough", "daykey", "block"]), ("city x block", ["daykey", "block"])):
        sizes = frame.groupby(keys).size().rename("n").reset_index()
        merged = frame.merge(sizes, on=keys)
        print(f"   {name:<16} groups {len(sizes):>4} | with 30+ {int((sizes['n'] >= 30).sum()):>4} | with 100+ {int((sizes['n'] >= 100).sum()):>4} | "
              f"trips in groups of 30+ {100 * (merged['n'] >= 30).mean():5.1f}% | of 100+ {100 * (merged['n'] >= 100).mean():5.1f}%")

# ---------------------------------------------------------------- 2
print()
print("=" * 78)
print("2. THE FOUR TEST HOLIDAYS: HOW EACH OPTION DOES")
print("=" * 78)

options = {
    "1. weekday table": (regular_train, with_key(holiday_test, "weekday")),
    "2. weekend table": (regular_train, with_key(holiday_test, "weekend")),
    "3. holidays Mar-Sep only": (holiday_train_period, with_key(holiday_test, "holiday")),
    "4. holidays Jan-Sep": (holiday_train_all, with_key(holiday_test, "holiday")),
}

overall_rows, holiday_rows = [], []
for name, (train, test) in options.items():
    typical, safe, nothing = answers(train, test)
    scores = score(test, typical, safe)
    scores.update({"option": name, "trips": len(test), "no answer at any level %": 100 * nothing.mean()})
    overall_rows.append(scores)
    for holiday, part in test.groupby("holiday_name"):
        part_scores = score(part, typical[part.index], safe[part.index])
        part_scores.update({"option": name, "holiday": holiday, "trips": len(part),
                            "actual median": part["duration_minutes"].median(),
                            "actual P90": part["duration_minutes"].quantile(QUANTILE)})
        holiday_rows.append(part_scores)

overall = pd.DataFrame(overall_rows).set_index("option")[["trips", "typical error", "within safe %", "pinball", "average safe", "no answer at any level %"]].round(2)
print("all four test holidays together:")
print(overall.to_string())

print()
detail = pd.DataFrame(holiday_rows)
for column, label in (("typical error", "typical error (minutes)"), ("within safe %", "share within the safe time (%)")):
    print(label + ", by holiday:")
    print(detail.pivot(index="holiday", columns="option", values=column).round(1).to_string())
    print()
print("actual figures of the test holidays (minutes):")
print(detail[detail["option"] == "1. weekday table"][["holiday", "trips", "actual median", "actual P90"]].round(1).to_string(index=False))
