"""Shared test setup: a tiny made-up model, built once and saved as an MLflow model folder."""

from pathlib import Path

import mlflow.pyfunc
import numpy as np
import pandas as pd
import pytest
from catboost import CatBoostRegressor, Pool

from travel_model import INPUTS, TravelTimeModel

TRAVEL_MODEL_FILE = Path(__file__).resolve().parents[1] / "src" / "travel_model.py"
BOROUGHS = {10: "Queens", 20: "Brooklyn", 30: "Manhattan"}


@pytest.fixture(scope="session")
def saved_model_folder(tmp_path_factory):
    """A tiny model for zones 10, 20 and 30, saved with MLflow. Returns the folder of the saved model."""
    folder = tmp_path_factory.mktemp("tiny_model")
    rng = np.random.default_rng(1)

    trips = pd.DataFrame({
        "zone": np.repeat(list(BOROUGHS), 20),
        "hour": rng.integers(0, 24, 60),
        "is_weekend": rng.integers(0, 2, 60),
    })
    trips["borough"] = trips["zone"].map(BOROUGHS)
    trips["duration_minutes"] = 20 + trips["zone"] / 2 + rng.normal(0, 3, 60)

    zone_table = trips.groupby(["zone", "borough"], as_index=False).agg(
        usual_minutes=("duration_minutes", "median"))
    train = trips.merge(zone_table, on=["zone", "borough"])

    model = CatBoostRegressor(
        loss_function="MultiQuantile:alpha=0.5,0.9", iterations=20, depth=2,
        thread_count=1, random_seed=1, verbose=0, allow_writing_files=False)
    model.fit(Pool(train[INPUTS], np.log(train["duration_minutes"]),
                   cat_features=["zone", "borough"]))

    model.save_model(str(folder / "model.cbm"))
    zone_table.to_parquet(folder / "zone_table.parquet")

    mlflow.pyfunc.save_model(
        path=str(folder / "saved"),
        python_model=TravelTimeModel(),
        artifacts={"catboost_model": str(folder / "model.cbm"),
                   "zone_table": str(folder / "zone_table.parquet")},
        code_paths=[str(TRAVEL_MODEL_FILE)],
        pip_requirements=["catboost", "pandas", "numpy", "mlflow"],
    )
    return folder / "saved"
