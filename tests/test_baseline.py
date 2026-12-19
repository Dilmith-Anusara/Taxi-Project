import pandas as pd
import pytest
from baseline import block_label, make_table


def test_weekday_last_hour_of_first_block():
  assert block_label("weekday", 4) == "00-04"

def test_weekday_first_hour_of_second_block():
  assert block_label("weekday", 5) == "05-06"

def test_weekday_middle_of_afternoon_block():
  assert block_label("weekday", 15) == "14-17"

@pytest.mark.parametrize("day_type, hour, expected", [
  ("weekday", 0, "00-04"),
  ("weekday", 4, "00-04"),
  ("weekday", 5, "05-06"),
  ("weekday", 6, "05-06"),
  ("weekday", 7, "07-11"),
  ("weekday", 11, "07-11"),
  ("weekday", 12, "12-13"),
  ("weekday", 13, "12-13"),
  ("weekday", 14, "14-17"),
  ("weekday", 17, "14-17"),
  ("weekday", 18, "18-19"),
  ("weekday", 19, "18-19"),
  ("weekday", 20, "20-23"),
  ("weekday", 23, "20-23"),
  ("weekend", 0, "00-09"),
  ("weekend", 9, "00-09"),
  ("weekend", 10, "10-11"),
  ("weekend", 11, "10-11"),
  ("weekend", 12, "12-17"),
  ("weekend", 17, "12-17"),
  ("weekend", 18, "18-20"),
  ("weekend", 20, "18-20"),
  ("weekend", 21, "21-23"),
  ("weekend", 23, "21-23"),
])
def test_block_label_first_and_last_hour_of_each_block(day_type, hour, expected):
  assert block_label(day_type, hour) == expected

def test_unknown_day_type_raises_an_error():
  with pytest.raises(KeyError):
    block_label("holiday", 15)

def test_hour_outside_the_day_raises_an_error():
  with pytest.raises(ValueError):
    block_label("weekday", 24)

def test_make_table_small_group_uses_all_trips():
  trips = pd.DataFrame({
    "zone": [1] * 10,
    "duration_minutes": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    "high_fare": [False] * 10,
  })

  table = make_table(trips, ["zone"])

  assert len(table) == 1
  assert table.loc[0, "n"] == 10
  assert table.loc[0, "median"] == 5.5
  assert table.loc[0, "p90"] == pytest.approx(9.1)

def test_make_table_takes_the_larger_p90_when_high_fare_trips_are_quicker():
  trips = pd.DataFrame({
    "zone": [1] * 40,
    "duration_minutes": [1] * 10 + list(range(1, 31)),
    "high_fare": [True] * 10 + [False] * 30,
  })

  table = make_table(trips, ["zone"])

  assert table.loc[0, "n"] == 40
  assert table.loc[0, "n_ordinary"] == 30
  assert table.loc[0, "p90_all"] == pytest.approx(26.1)
  assert table.loc[0, "p90_ordinary"] == pytest.approx(27.1)
  assert table.loc[0, "p90"] == pytest.approx(27.1)

def test_make_table_ignores_the_ordinary_figure_below_30_ordinary_trips():
  trips = pd.DataFrame({
    "zone": [1] * 39,
    "duration_minutes": [1] * 10 + list(range(1, 30)),
    "high_fare": [True] * 10 + [False] * 29,
  })

  table = make_table(trips, ["zone"])

  assert table.loc[0, "n_ordinary"] == 29
  assert table.loc[0, "p90_ordinary"] == pytest.approx(26.2)
  assert table.loc[0, "p90_all"] == pytest.approx(25.2)
  assert table.loc[0, "p90"] == pytest.approx(25.2)