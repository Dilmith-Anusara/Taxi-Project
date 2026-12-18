import pytest
from baseline import block_label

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