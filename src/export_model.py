"""Copy the champion model into model/, so the service can run without the MLflow database.

It also writes src/page/zones.json, the list of pickup areas shown on the web page.

Run from the repo root after a new model becomes champion: python src/export_model.py
"""

import json
import shutil
from pathlib import Path

import mlflow
import mlflow.pyfunc
import pandas as pd
import yaml
from mlflow import MlflowClient

CHAMPION = "models:/jfk_travel_time@champion"
FOLDER = Path("model")

mlflow.set_tracking_uri("sqlite:///mlflow.db")
version = MlflowClient().get_model_version_by_alias("jfk_travel_time", "champion").version
champion = mlflow.pyfunc.load_model(CHAMPION)

# 1. Replace the old copy
if FOLDER.exists():
  shutil.rmtree(FOLDER)
mlflow.artifacts.download_artifacts(CHAMPION, dst_path=str(FOLDER))

# 2. Remove the folder paths of this computer from the model's description
description_file = FOLDER / "MLmodel"
description = yaml.safe_load(description_file.read_text(encoding="utf-8"))
description.pop("artifact_path", None)
for artifact in description["flavors"]["python_function"]["artifacts"].values():
  artifact["uri"] = artifact["path"]
description_file.write_text(yaml.safe_dump(description), encoding="utf-8")

# 3. Check that the copy gives the same answers as the champion, for every zone, hour and day type
zones = champion.unwrap_python_model().zone_table.index
questions = pd.DataFrame(
  [(zone, hour, is_weekend) for zone in zones for hour in range(24) for is_weekend in [0, 1]],
  columns=["zone", "hour", "is_weekend"],
)
copy = mlflow.pyfunc.load_model(str(FOLDER))
if not copy.predict(questions).equals(champion.predict(questions)):
  raise SystemExit("The copy does not give the same answers as the champion. Do not use it.")

# 4. Write the pickup areas the model knows, with their names, for the web page
names = pd.read_parquet("data/processed/zones.parquet").set_index("LocationID")["Zone"]
areas = []
for row in champion.unwrap_python_model().zone_table.itertuples():
  areas.append({"id": int(row.Index), "name": names[row.Index], "borough": row.borough, "trips": int(row.train_trips)})
areas.sort(key=lambda area: area["name"])
Path("src/page/zones.json").write_text(json.dumps(areas, indent=0) + "\n", encoding="utf-8")

print(f"model version {version} copied to {FOLDER}/ | same answers on all {len(questions)} questions")
