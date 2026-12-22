"""Tests for the monitoring measures and their warning and alarm levels."""

import pandas as pd
import pytest

from measures import measures, measure_ranges, share_status, error_status


def four_trips():
    return pd.DataFrame({
        "day": [1, 1, 2, 3],
        "duration_minutes": [20, 40, 30, 70],
        "typical_minutes": [30, 30, 30, 30],
        "safe_minutes": [50, 50, 50, 50],
    })


def test_measures_on_four_trips():
    result = measures(four_trips())
    assert result["share_within_safe"] == pytest.approx(75)
    assert result["average_error"] == pytest.approx(15)
    assert result["median_error"] == pytest.approx(5)
    assert result["share_slower"] == pytest.approx(50)
    assert result["average_safe"] == pytest.approx(50)
    assert result["pinball"] == pytest.approx(6)


@pytest.mark.parametrize("share, expected", [
    (81.9, "alarm"),
    (82, "warning"),
    (86.9, "warning"),
    (87, "OK"),
])
def test_share_status(share, expected):
    assert share_status(share) == expected


@pytest.mark.parametrize("error, expected", [
    (8.6, "OK"),
    (8.61, "warning"),
    (9.3, "warning"),
    (9.31, "alarm"),
])
def test_error_status(error, expected):
    assert error_status(error) == expected


def test_ranges_are_ordered_and_repeatable():
    low, high = measure_ranges(four_trips(), resamples=50)
    low_again, high_again = measure_ranges(four_trips(), resamples=50)
    assert (low <= high).all()
    assert low.equals(low_again)
    assert high.equals(high_again)