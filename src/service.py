import os
import pandas as pd

import mlflow
import mlflow.pyfunc
from fastapi import FastAPI, HTTPException

from datetime import datetime
from pydantic import BaseModel

TRACKING_URI = os.environ.get("TRACKING_URI", "sqlite:///mlflow.db")
MODEL_URI = os.environ.get("MODEL_URI", "models:/jfk_travel_time@champion")

mlflow.set_tracking_uri(TRACKING_URI)
model = mlflow.pyfunc.load_model(MODEL_URI)

app = FastAPI()

@app.get("/health")
def health():
  return {"status":"ok", "model":MODEL_URI}

class TripQuestion(BaseModel):
  zone: int
  pickup_time: datetime
  time_zone: str | None = None

@app.post("/predict")
def predict(question: TripQuestion):
  hour = question.pickup_time.hour
  is_weekend = 1 if question.pickup_time.weekday() >= 5 else 0
  asked = pd.DataFrame({"zone": [question.zone], "hour": [hour], "is_weekend": [is_weekend]})
  
  try:
    answers = model.predict(asked)
  except ValueError as error:
    raise HTTPException(status_code = 422, detail = str(error))
  
  return {
    "typical_minutes": float(answers.loc[0, "typical_minutes"]),
    "safe_minutes": float(answers.loc[0, "safe_minutes"]),
    "hour": hour,
    "is_weekend": is_weekend,
  }