import os
import pandas as pd
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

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

NEW_YORK = ZoneInfo("America/New_York")

def new_york_time(pickup_time, time_zone):
  if time_zone is not None:
    try:
      zone = ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError):
      raise HTTPException(status_code=422, detail=f"unknown time zone {time_zone}")

    if pickup_time.tzinfo is None:
      pickup_time = pickup_time.replace(tzinfo=zone)
    elif pickup_time.utcoffset() != pickup_time.astimezone(zone).utcoffset():
      raise HTTPException(status_code=422, detail="the offset in pickup_time does not match time_zone")

  if pickup_time.tzinfo is None:
    return pickup_time
  return pickup_time.astimezone(NEW_YORK)

@app.post("/predict")
def predict(question: TripQuestion):
  new_york = new_york_time(question.pickup_time, question.time_zone)
  hour = new_york.hour
  is_weekend = 1 if new_york.weekday() >= 5 else 0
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
    "new_york_time": new_york.isoformat(),
  }
