"""Tests for the final model: the tiny model from conftest.py is loaded back from its folder and asked questions."""

import mlflow.pyfunc
import pandas as pd
import pytest


@pytest.fixture(scope="module")
def loaded_model(saved_model_folder):
    return mlflow.pyfunc.load_model(str(saved_model_folder))


def test_unknown_zone_raises_an_error(loaded_model):
    questions = pd.DataFrame({"zone": [10, 99], "hour": [8, 8], "is_weekend": [0, 0]})
    with pytest.raises(ValueError, match="99"):
        loaded_model.predict(questions)


def test_answers_have_two_columns_and_the_safe_time_is_never_below_the_typical_time(loaded_model):
    questions = pd.DataFrame({"zone": [10, 20, 30], "hour": [8, 9, 10], "is_weekend": [0, 1, 0]})
    answers = loaded_model.predict(questions)
    assert list(answers.columns) == ["typical_minutes", "safe_minutes"]
    assert len(answers) == 3
    assert (answers["safe_minutes"] >= answers["typical_minutes"]).all()
