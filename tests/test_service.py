"""Tests for src/service.py. The service runs on the tiny model from conftest.py, not on mlflow.db."""

from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

MODEL_COPY = Path(__file__).resolve().parents[1] / "model"


@pytest.fixture(scope="module")
def client(saved_model_folder, tmp_path_factory):
    tracking_db = tmp_path_factory.mktemp("tracking") / "mlflow.db"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MODEL_URI", str(saved_model_folder))
        patch.setenv("TRACKING_URI", f"sqlite:///{tracking_db.as_posix()}")
        import service   # reads MODEL_URI when it is first imported
    return TestClient(service.app)


def ask(client, zone=10, pickup_time="2026-12-24T15:00:00", **more):
    return client.post("/predict", json={"zone": zone, "pickup_time": pickup_time, **more})


def test_a_normal_question_returns_all_seven_fields(client):
    response = ask(client)
    assert response.status_code == 200
    answer = response.json()
    assert set(answer) == {"typical_minutes", "safe_minutes", "hour", "is_weekend",
                           "new_york_time", "model_version", "model_id"}
    assert answer["hour"] == 15
    assert answer["is_weekend"] == 0
    assert answer["model_version"] is None     # the tiny model is loaded from a folder, not from the registry
    assert answer["model_id"] is None          # and it was saved with save_model, which gives no model ID


@pytest.mark.parametrize("zone", [10, 20, 30])
def test_the_safe_time_is_never_below_the_typical_time(client, zone):
    answer = ask(client, zone=zone).json()
    assert answer["safe_minutes"] >= answer["typical_minutes"]


def test_a_zone_that_is_not_a_number_gives_422(client):
    assert ask(client, zone="abc").status_code == 422


def test_a_zone_with_no_training_trips_gives_422_with_the_model_message(client):
    response = ask(client, zone=99999)
    assert response.status_code == 422
    assert "99999" in response.json()["detail"]


@pytest.mark.parametrize("pickup_time, name", [
    ("2026-12-25T10:00:00", "Christmas Day"),
    ("2026-07-03T10:00:00", "Independence Day (observed)"),
])
def test_a_holiday_gives_422_and_names_the_holiday(client, pickup_time, name):
    response = ask(client, pickup_time=pickup_time)
    assert response.status_code == 422
    assert name in response.json()["detail"]


def test_a_time_in_another_time_zone_is_read_in_new_york_time(client):
    colombo = ask(client, pickup_time="2026-12-24T15:00:00", time_zone="Asia/Colombo").json()
    assert colombo["hour"] == 4
    assert colombo["new_york_time"].startswith("2026-12-24T04:30")

    utc = ask(client, pickup_time="2026-12-24T20:00:00Z").json()
    assert utc["hour"] == 15


def test_saturday_is_a_weekend_and_thursday_is_not(client):
    assert ask(client, pickup_time="2026-12-26T15:00:00").json()["is_weekend"] == 1
    assert ask(client, pickup_time="2026-12-24T15:00:00").json()["is_weekend"] == 0


def test_an_offset_that_disagrees_with_the_time_zone_gives_422(client):
    response = ask(client, pickup_time="2026-12-24T15:00:00-05:00", time_zone="Asia/Colombo")
    assert response.status_code == 422
    assert "does not match" in response.json()["detail"]


def test_an_unknown_time_zone_name_gives_422(client):
    response = ask(client, time_zone="Mars/Base1")
    assert response.status_code == 422
    assert "unknown time zone" in response.json()["detail"]


def test_health_says_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_the_main_address_opens_the_page(client):
    reply = client.get("/")
    assert reply.status_code == 200
    assert "How long is a taxi to JFK?" in reply.text


def test_the_page_lists_exactly_the_zones_of_the_model_copy(client):
    on_page = [area["id"] for area in client.get("/zones.json").json()]
    in_model = pd.read_parquet(MODEL_COPY / "artifacts" / "zone_table.parquet")["zone"]
    assert sorted(on_page) == sorted(in_model)
