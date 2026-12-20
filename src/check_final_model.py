"""Load the newest registered version of the final model and compare it with its reference answers."""

import mlflow
import mlflow.pyfunc
import pandas as pd
from mlflow import MlflowClient

MODEL_NAME = "jfk_travel_time"

mlflow.set_tracking_uri("sqlite:///mlflow.db")
client = MlflowClient()

versions = client.search_model_versions(f"name='{MODEL_NAME}'")
newest = max(versions, key=lambda version: int(version.version))
print("checking version", newest.version)

reference_path = client.download_artifacts(newest.run_id, "reference_answers.parquet")
reference = pd.read_parquet(reference_path)

loaded = mlflow.pyfunc.load_model(f"models:/{MODEL_NAME}/{newest.version}")
answers = loaded.predict(reference[["zone", "hour", "is_weekend"]])

typical_gap = (answers["typical_minutes"] - reference["typical_minutes"]).abs().max()
safe_gap = (answers["safe_minutes"] - reference["safe_minutes"]).abs().max()
print("questions asked", len(reference))
print("largest gap, typical time", typical_gap)
print("largest gap, safe time", safe_gap)

MAX_GAP = 0.01    # minutes

if len(answers) != len(reference) or answers.isna().any().any():
    raise SystemExit(f"Stopped: version {newest.version} returned missing or too few answers")

if typical_gap > MAX_GAP or safe_gap > MAX_GAP:
    raise SystemExit(f"Stopped: version {newest.version} gives different answers than its reference answers")

client.set_registered_model_alias(MODEL_NAME, "champion", newest.version)
print(f"version {newest.version} passed; the alias champion now points to it")