"""Tests for src/holiday_dates.py: the one copy of the holiday rule."""

import datetime

import pytest

from holiday_dates import MONDAY, holidays_in_years, last_weekday


def dates_of(years):
    return {holiday_date: name for holiday_date, name in holidays_in_years(years)}


def test_saturday_holiday_also_marks_the_friday_before():
    found = dates_of([2026])
    assert found[datetime.date(2026, 7, 4)] == "Independence Day"
    assert found[datetime.date(2026, 7, 3)] == "Independence Day (observed)"


def test_sunday_holiday_also_marks_the_monday_after():
    assert dates_of([2023])[datetime.date(2023, 1, 2)] == "New Year's Day (observed)"
    assert dates_of([2027])[datetime.date(2027, 7, 5)] == "Independence Day (observed)"


def test_a_year_with_no_holiday_on_a_weekend_has_exactly_eleven_dates():
    assert len(holidays_in_years([2025])) == 11


@pytest.mark.parametrize("holiday_date, name", [
    (datetime.date(2025, 1, 20), "Martin Luther King Jr. Day"),
    (datetime.date(2025, 2, 17), "Washington's Birthday"),
    (datetime.date(2025, 5, 26), "Memorial Day"),
    (datetime.date(2025, 9, 1), "Labor Day"),
    (datetime.date(2025, 10, 13), "Columbus Day"),
    (datetime.date(2025, 11, 27), "Thanksgiving Day"),
])
def test_holidays_that_float_land_on_the_right_day(holiday_date, name):
    assert dates_of([2025])[holiday_date] == name


def test_last_monday_of_may_when_it_is_the_31st():
    assert last_weekday(2027, 5, MONDAY) == datetime.date(2027, 5, 31)


def test_several_years_at_once():
    assert len(holidays_in_years([2025, 2026])) == 23