import os
from pathlib import Path

import pandas as pd
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import mlflow
import mlflow.pyfunc
from mlflow import MlflowClient
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from datetime import datetime
from pydantic import BaseModel
from holiday_dates import holidays_in_years

TRACKING_URI = os.environ.get("TRACKING_URI", "sqlite:///mlflow.db")
MODEL_URI = os.environ.get("MODEL_URI", "models:/jfk_travel_time@champion")

mlflow.set_tracking_uri(TRACKING_URI)
model = mlflow.pyfunc.load_model(MODEL_URI)


def registry_version(model_uri):
  if not model_uri.startswith("models:/") or "@" not in model_uri:
    return None
  name, alias = model_uri[len("models:/"):].split("@")
  return MlflowClient().get_model_version_by_alias(name, alias).version


MODEL_VERSION = registry_version(MODEL_URI)
MODEL_ID = model.metadata.model_id

PAGE = Path(__file__).parent / "page"

app = FastAPI()

@app.get("/", include_in_schema=False)
def home():
  return FileResponse(PAGE / "index.html")

@app.get("/zones.json", include_in_schema=False)
def zones():
  return FileResponse(PAGE / "zones.json")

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

def holiday_name(day):
  for holiday_date, name in holidays_in_years([day.year]):
    if holiday_date == day:
      return name
  return None

@app.post("/predict")
def predict(question: TripQuestion):
  new_york = new_york_time(question.pickup_time, question.time_zone)
  holiday = holiday_name(new_york.date())
  if holiday is not None:
    raise HTTPException(status_code=422, detail=f"no answer for holidays: {new_york.date()} is {holiday}")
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
    "model_version": MODEL_VERSION,
    "model_id": MODEL_ID,
  }
