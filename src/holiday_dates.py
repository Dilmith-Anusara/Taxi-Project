"""The US federal holidays, in one place. Used by src/clean.py and by the service."""

import datetime

MONDAY = 0
THURSDAY = 3


def nth_weekday(year, month, weekday, n):
    first_day = datetime.date(year, month, 1)
    days_to_first = (weekday - first_day.weekday()) % 7
    return first_day + datetime.timedelta(days=days_to_first + 7 * (n - 1))


def last_weekday(year, month, weekday):
    if month == 12:
        first_of_next_month = datetime.date(year + 1, 1, 1)
    else:
        first_of_next_month = datetime.date(year, month + 1, 1)
    last_day = first_of_next_month - datetime.timedelta(days=1)
    days_back = (last_day.weekday() - weekday) % 7
    return last_day - datetime.timedelta(days=days_back)


def holidays_in_years(years):
    """Every holiday date for the given years, as a list of (date, name)."""
    holiday_rows = []
    for year in years:
        holiday_rows.append((datetime.date(year, 1, 1), "New Year's Day"))
        holiday_rows.append((nth_weekday(year, 1, MONDAY, 3), "Martin Luther King Jr. Day"))
        holiday_rows.append((nth_weekday(year, 2, MONDAY, 3), "Washington's Birthday"))
        holiday_rows.append((last_weekday(year, 5, MONDAY), "Memorial Day"))
        holiday_rows.append((datetime.date(year, 6, 19), "Juneteenth"))
        holiday_rows.append((datetime.date(year, 7, 4), "Independence Day"))
        holiday_rows.append((nth_weekday(year, 9, MONDAY, 1), "Labor Day"))
        holiday_rows.append((nth_weekday(year, 10, MONDAY, 2), "Columbus Day"))
        holiday_rows.append((datetime.date(year, 11, 11), "Veterans Day"))
        holiday_rows.append((nth_weekday(year, 11, THURSDAY, 4), "Thanksgiving Day"))
        holiday_rows.append((datetime.date(year, 12, 25), "Christmas Day"))

    # A holiday on a Saturday is also marked on the Friday before it, and one on a Sunday
    # also on the Monday after it (the day the government observes it).
    observed_rows = []
    for holiday_date, holiday_name in holiday_rows:
        if holiday_date.weekday() == 5:
            observed_rows.append((holiday_date - datetime.timedelta(days=1), holiday_name + " (observed)"))
        if holiday_date.weekday() == 6:
            observed_rows.append((holiday_date + datetime.timedelta(days=1), holiday_name + " (observed)"))
    return holiday_rows + observed_rows