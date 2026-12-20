"""Fit the final CatBoost model on March to December 2025 and save it (stage 7, piece C)."""

import pandas as pd
import tempfile
import catboost
import mlflow
import mlflow.pyfunc
from travel_model import TravelTimeModel
import duckdb
import numpy as np
from catboost import CatBoostRegressor, Pool

con = duckdb.connect()

trips = con.sql("""
  SELECT month(t.tpep_pickup_datetime) AS month,
         hour(t.tpep_pickup_datetime) AS hour,
         CASE WHEN t.day_type = 'weekend' THEN 1 ELSE 0 END AS is_weekend,
         t.PULocationID AS zone,
         z.Borough AS borough,
         t.duration_minutes
  FROM read_parquet('data/processed/trips_2025.parquet') AS t
  LEFT JOIN read_parquet('data/processed/zones.parquet') AS z ON z.LocationID = t.PULocationID
  WHERE t.day_type IN ('weekday', 'weekend')
    AND month(t.tpep_pickup_datetime) >= 3
  ORDER BY t.tpep_pickup_datetime, t.PULocationID, t.duration_minutes
""").df()

print("training trips", len(trips))
print("months", sorted(trips["month"].unique()))

zone_table = con.sql("""
  SELECT zone,
         borough,
         median(duration_minutes) AS usual_minutes,
         count(*) AS train_trips
  FROM trips
  GROUP BY zone, borough
  ORDER BY zone
""").df()

print("zones in the table", len(zone_table))
print("different zones", zone_table["zone"].nunique())
print("trips with no borough", trips["borough"].isna().sum())
print(zone_table.sort_values("train_trips").head(5))

INPUTS = ["zone", "borough", "usual_minutes", "hour", "is_weekend"]

train = con.sql("""
  SELECT t.zone, t.borough, u.usual_minutes, t.hour, t.is_weekend, t.duration_minutes
  FROM trips AS t
  JOIN zone_table AS u ON u.zone = t.zone
""").df()

print("training rows", len(train))
print(train.head())

TRY_4 = {"depth": 4, "learning_rate": 0.04733939941273726, "iterations": 850, "l2_leaf_reg": 26.93021084326522}

model = CatBoostRegressor(
    thread_count=1,
    loss_function="MultiQuantile:alpha=0.5,0.9",
    iterations=TRY_4["iterations"],
    learning_rate=TRY_4["learning_rate"],
    depth=TRY_4["depth"],
    l2_leaf_reg=TRY_4["l2_leaf_reg"],
    random_seed=1,
    verbose=0,
    allow_writing_files=False,
)

training_pool = Pool(train[INPUTS], np.log(train["duration_minutes"]), cat_features=["zone", "borough"])
model.fit(training_pool)
print("model fitted, trees:", model.tree_count_)

questions = pd.DataFrame(
    [(zone, hour, weekend) for zone in zone_table["zone"] for hour in range(24) for weekend in (0, 1)],
    columns=["zone", "hour", "is_weekend"],
)
question_inputs = questions.merge(zone_table[["zone", "borough", "usual_minutes"]], on="zone")
fitted_answers = np.exp(model.predict(Pool(question_inputs[INPUTS], cat_features=["zone", "borough"])))
questions["typical_minutes"] = fitted_answers[:, 0]
questions["safe_minutes"] = np.maximum(fitted_answers[:, 1], fitted_answers[:, 0])



mlflow.set_tracking_uri("sqlite:///mlflow.db")
mlflow.set_experiment("jfk-travel-time")

with tempfile.TemporaryDirectory() as folder:
    model.save_model(f"{folder}/model.cbm")
    zone_table.to_parquet(f"{folder}/zone_table.parquet", index=False)

    questions.to_parquet(f"{folder}/reference_answers.parquet", index=False)

    with mlflow.start_run(run_name="final_model | March to December 2025"):
        mlflow.log_params({
            "model": "catboost_try_4_borough",
            "training_months": "2025-03 to 2025-12",
            "training_trips": len(train),
            "zones": len(zone_table),
            "catboost_version": catboost.__version__,
        })
        mlflow.log_params(TRY_4)
        mlflow.log_artifact(f"{folder}/reference_answers.parquet")
        info = mlflow.pyfunc.log_model(
            name="final_model",
            registered_model_name="jfk_travel_time",
            python_model=TravelTimeModel(),
            artifacts={"catboost_model": f"{folder}/model.cbm", "zone_table": f"{folder}/zone_table.parquet"},
            code_paths=["src/travel_model.py"],
            pip_requirements=[f"catboost=={catboost.__version__}", "pandas", "numpy", f"mlflow=={mlflow.__version__}"],
        )

print("saved:", info.model_uri)