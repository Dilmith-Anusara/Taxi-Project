"""Tests for src/clean.py on a small fake raw folder.

The test builds, in a temporary folder, a fake zone map, a fake zone lookup and one fake monthly
trip file. It runs src/clean.py on them (nothing in data/ is read or written) and checks which
fake trips survive and how many each rule removes.

Each fake trip is built to break exactly one rule and to be fine for all the others.
"""

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
import shapefile

CLEAN_SCRIPT = Path(__file__).parent.parent / "src" / "clean.py"

# Zone numbers used in the fake data.
JFK = 132
NEAR_ZONE = 10       # touches JFK on the fake map, so it is 0 miles away
FAR_ZONE = 20        # exactly 5 miles from JFK on the fake map
UNKNOWN_ZONE = 264   # has no outline on the map; rule 6 removes it


def write_fake_map(raw_folder):
    """Three square zones, 1000 feet wide. The map distance is in feet, and 5280 feet is a mile."""
    map_folder = raw_folder / "taxi_zones" / "taxi_zones"
    map_folder.mkdir(parents=True)

    # (zone number, name, left edge in feet). JFK covers x from 0 to 1000.
    zones = [
        (JFK, "JFK Airport", 0),
        (NEAR_ZONE, "Near Zone", 1000),     # starts where JFK ends: distance 0
        (FAR_ZONE, "Far Zone", 27400),      # starts 26400 feet after JFK ends: 26400 / 5280 = 5 miles
    ]

    with shapefile.Writer(str(map_folder / "taxi_zones")) as writer:
        writer.field("LocationID", "N")
        writer.field("zone", "C")
        writer.field("borough", "C")
        for zone_number, name, left in zones:
            right = left + 1000
            writer.poly([[[left, 0], [left, 1000], [right, 1000], [right, 0], [left, 0]]])
            writer.record(zone_number, name, "Queens")


def write_fake_lookup(raw_folder):
    lookup = pd.DataFrame({
        "LocationID": [NEAR_ZONE, FAR_ZONE, JFK, UNKNOWN_ZONE, 265],
        "Borough": ["Queens", "Queens", "Queens", "Unknown", "Unknown"],
        "Zone": ["Near Zone", "Far Zone", "JFK Airport", "NV", "Outside of NYC"],
        "service_zone": ["Boro Zone", "Boro Zone", "Airports", "N/A", "N/A"],
    })
    lookup.to_csv(raw_folder / "taxi_zone_lookup.csv", index=False)


def make_trip(label, minutes=25, distance=8.0, fare=30.0, pickup_zone=FAR_ZONE,
              dropoff_zone=JFK, pickup="2025-01-15 10:00:00"):
    """One fake trip. Without changes it is a normal weekday trip that no rule removes."""
    pickup_time = pd.Timestamp(pickup)
    return {
        "label": label,
        "tpep_pickup_datetime": pickup_time,
        "tpep_dropoff_datetime": pickup_time + pd.Timedelta(minutes=minutes),
        "PULocationID": pickup_zone,
        "DOLocationID": dropoff_zone,
        "trip_distance": distance,
        "fare_amount": fare,
    }


def make_fake_trips():
    trips = pd.DataFrame([
        # These twelve must survive.
        make_trip("normal"),
        make_trip("edge_distance", distance=4.5, minutes=20, fare=20.0),    # 4.5 is the map minimum (5) minus 0.5: kept
        make_trip("just_under_three_hours", distance=20.0, minutes=179, fare=60.0),
        make_trip("high_fare", distance=5.0, minutes=20, fare=80.0),        # kept, but marked as a high-fare trip
        make_trip("new_years_day", pickup="2025-01-01 10:00:00"),           # kept, day type holiday
        make_trip("saturday", pickup="2025-01-18 10:00:00"),                # kept, day type weekend
        make_trip("exactly_5_mph", distance=5.0, minutes=60, fare=30.0),    # kept: 5 miles in 60 minutes is exactly 5 mph
        make_trip("tiny_trip_at_ceiling", pickup_zone=NEAR_ZONE, distance=0.5, minutes=4, fare=8.25),   # kept: 8.25 is exactly the fare ceiling for 0.5 miles and 4 minutes
        make_trip("spring_clock_change", pickup="2025-03-09 01:40:00", minutes=85),   # clock reads 01:40 to 03:05, but only 25 minutes passed
        make_trip("autumn_clock_change", pickup="2025-11-02 01:50:00", minutes=-35),  # clock reads 01:50 to 01:15, but 25 minutes passed
        make_trip("zero_fare", fare=0.0),                                  # kept: rule 5 removes only a fare below 0
        make_trip("exactly_one_mile", pickup_zone=NEAR_ZONE, distance=1.0, minutes=10, fare=100.0),   # kept: a tiny trip is below 1 mile

        # One trip for each rule, in the order of the rules in clean.py.
        make_trip("starts_at_jfk", pickup_zone=JFK),                                              # rule 1
        make_trip("zero_duration", minutes=0),                                                    # rule 2
        make_trip("too_short_for_zone", distance=2.0, minutes=10, fare=10.0),                     # rule 3, distance
        make_trip("too_fast", distance=20.0, minutes=10, fare=60.0),                              # rule 3, 120 mph
        make_trip("exactly_60_mph", distance=60.0, minutes=60, fare=150.0),                       # rule 3, removed: 60 mph or more
        make_trip("too_slow", distance=6.0, minutes=120, fare=40.0),                              # rule 3, 3 mph
        make_trip("tiny_trip_high_fare", pickup_zone=NEAR_ZONE, distance=0.5, minutes=3, fare=100.0),  # rule 3, tiny trip
        make_trip("three_hours", distance=20.0, minutes=180, fare=60.0),                          # rule 4, exactly 3 hours
        make_trip("negative_fare", fare=-5.0),                                                    # rule 5
        make_trip("unknown_zone_265", pickup_zone=265),                                           # rule 6, the other unknown zone
        make_trip("unknown_zone", pickup_zone=UNKNOWN_ZONE),                                     # rule 6

        # Does not end at JFK, so it never enters the log.
        make_trip("goes_elsewhere", dropoff_zone=NEAR_ZONE),
    ])

    # The script reads these columns as 32-bit whole numbers.
    trips["PULocationID"] = trips["PULocationID"].astype("int32")
    trips["DOLocationID"] = trips["DOLocationID"].astype("int32")
    return trips


@pytest.fixture(scope="module")
def cleaned(tmp_path_factory):
    """Build the fake raw folder, run clean.py on it once, and hand the results to the tests."""
    raw_folder = tmp_path_factory.mktemp("raw")
    processed_folder = tmp_path_factory.mktemp("processed")

    write_fake_map(raw_folder)
    write_fake_lookup(raw_folder)
    make_fake_trips().to_parquet(raw_folder / "yellow_tripdata_2025-01.parquet", index=False)

    # "-X utf8" lets clean.py print the table boxes of its report when its output is captured (Windows).
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(CLEAN_SCRIPT), "2025", raw_folder.as_posix(), processed_folder.as_posix()],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stdout + result.stderr

    return {
        "trips": pd.read_parquet(processed_folder / "trips_2025.parquet"),
        "log": pd.read_parquet(processed_folder / "cleaning_log_2025.parquet"),
    }


def test_the_right_trips_survive(cleaned):
    survivors = set(cleaned["trips"]["label"])
    assert survivors == {
        "normal", "edge_distance", "exactly_5_mph", "zero_fare", "exactly_one_mile",
        "tiny_trip_at_ceiling", "spring_clock_change", "autumn_clock_change",
        "just_under_three_hours", "high_fare", "new_years_day", "saturday",
    }


def test_each_rule_removes_the_expected_trips(cleaned):
    log = cleaned["log"].sort_values("rule_number")
    assert list(log["rule_number"]) == [1, 2, 3, 4, 5, 6, 7, 8, 9]
    # One trip per step, except step 4 (speed of 60 mph or more: too_fast and exactly_60_mph)
    # and step 9 (pickup zone 264 or 265: one trip each).
    assert list(log["rows_removed"]) == [1, 1, 1, 2, 1, 1, 1, 1, 2]


def test_the_log_starts_and_ends_with_the_right_counts(cleaned):
    log = cleaned["log"].sort_values("rule_number")
    assert log["rows_in"].iloc[0] == 23    # 24 fake trips, one of them does not end at JFK
    assert log["rows_out"].iloc[-1] == 12


def test_trips_over_a_clock_change_get_the_real_duration(cleaned):
    trips = cleaned["trips"].set_index("label")
    assert trips.loc["spring_clock_change", "duration_minutes"] == pytest.approx(25)
    assert trips.loc["autumn_clock_change", "duration_minutes"] == pytest.approx(25)


def test_day_types_and_the_high_fare_mark(cleaned):
    trips = cleaned["trips"].set_index("label")
    assert trips.loc["normal", "day_type"] == "weekday"
    assert trips.loc["saturday", "day_type"] == "weekend"
    assert trips.loc["new_years_day", "day_type"] == "holiday"
    assert trips.loc["high_fare", "high_fare"]
    assert not trips.loc["normal", "high_fare"]
