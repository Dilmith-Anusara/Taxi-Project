"""The final model as one MLflow model: zone, hour and weekend in, typical and safe minutes out."""

import mlflow.pyfunc
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool

INPUTS = ["zone", "borough", "usual_minutes", "hour", "is_weekend"]


class TravelTimeModel(mlflow.pyfunc.PythonModel):

    def load_context(self, context):
        self.model = CatBoostRegressor()
        self.model.load_model(context.artifacts["catboost_model"])
        self.zone_table = pd.read_parquet(context.artifacts["zone_table"]).set_index("zone")

    def predict(self, context, model_input, params=None):
        zones = model_input["zone"]
        missing = sorted(set(zones) - set(self.zone_table.index))
        if missing:
            raise ValueError(f"no training trips for zone(s) {missing}")

        rows = pd.DataFrame({
            "zone": zones.to_numpy(),
            "borough": self.zone_table.loc[zones, "borough"].to_numpy(),
            "usual_minutes": self.zone_table.loc[zones, "usual_minutes"].to_numpy(),
            "hour": model_input["hour"].to_numpy(),
            "is_weekend": model_input["is_weekend"].to_numpy(),
        })
        answers = np.exp(self.model.predict(Pool(rows[INPUTS], cat_features=["zone", "borough"])))
        return pd.DataFrame({
            "typical_minutes": answers[:, 0],
            "safe_minutes": np.maximum(answers[:, 1], answers[:, 0]),
        })