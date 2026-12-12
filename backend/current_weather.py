from datetime import UTC, datetime, timedelta
from http.client import HTTPException as HTTPClientError
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlencode
from urllib.request import urlopen

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, FiniteFloat


LATITUDE, LONGITUDE = 30.7333, 76.7794
WEATHER_URL = "https://api.open-meteo.com/v1/forecast?" + urlencode({
    "latitude": LATITUDE,
    "longitude": LONGITUDE,
    "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
    "temperature_unit": "celsius",
    "wind_speed_unit": "kmh",
    "precipitation_unit": "mm",
    "timeformat": "unixtime",
    "timezone": "GMT",
    "forecast_days": 1,
})
REFRESH_SECONDS = 15 * 60
RETRY_SECONDS = 60
STALE_AFTER = timedelta(minutes=45)


class CurrentUnits(BaseModel):
    time: Literal["unixtime"]
    interval: Literal["seconds"]
    temperature_2m: Literal["°C"]
    relative_humidity_2m: Literal["%"]
    precipitation: Literal["mm"]
    wind_speed_10m: Literal["km/h"]


class Conditions(BaseModel):
    time: Annotated[int, Field(gt=0, lt=4_102_444_800)]
    interval: Literal[900]
    temperature_2m: FiniteFloat | None
    relative_humidity_2m: Annotated[FiniteFloat, Field(ge=0, le=100)] | None
    precipitation: Annotated[FiniteFloat, Field(ge=0)] | None
    wind_speed_10m: Annotated[FiniteFloat, Field(ge=0)] | None


class ForecastResponse(BaseModel):
    latitude: Annotated[FiniteFloat, Field(ge=-90, le=90)]
    longitude: Annotated[FiniteFloat, Field(ge=-180, le=180)]
    utc_offset_seconds: Literal[0]
    current_units: CurrentUnits
    current: Conditions


def fetch_weather() -> ForecastResponse:
    with urlopen(WEATHER_URL, timeout=3) as response:
        return ForecastResponse.model_validate_json(response.read(16_384))


def create_weather_reader():
    gate = Lock()
    sample = None
    next_attempt = 0.0
    refresh_failed = False

    def read(city_id: str):
        nonlocal sample, next_attempt, refresh_failed
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        with gate:
            if monotonic() >= next_attempt:
                try:
                    model = fetch_weather()
                    conditions = model.current
                    retrieved_at = datetime.now(UTC)
                    valid_at = datetime.fromtimestamp(conditions.time, UTC)
                    values = conditions.model_dump(exclude={"time", "interval"})
                    if (
                        valid_at > retrieved_at
                        or (sample and valid_at < sample["valid_at"])
                        or not any(value is not None for value in values.values())
                    ):
                        raise ValueError("Model timestamp or conditions are invalid.")
                    sample = {
                        "city_id": city_id,
                        "source": "Open-Meteo",
                        "source_url": WEATHER_URL,
                        "license": "CC BY 4.0",
                        "observation_kind": "current_weather_model_estimate",
                        "requested_location": {"latitude": LATITUDE, "longitude": LONGITUDE},
                        "grid_center": {"latitude": model.latitude, "longitude": model.longitude},
                        "valid_at": valid_at,
                        "retrieved_at": retrieved_at,
                        "interval_seconds": conditions.interval,
                        "values": values,
                        "units": model.current_units.model_dump(exclude={"time", "interval"}),
                    }
                    refresh_failed = False
                    next_attempt = monotonic() + REFRESH_SECONDS
                except (OSError, HTTPClientError, ValueError):
                    refresh_failed = True
                    next_attempt = monotonic() + RETRY_SECONDS

            if sample is None:
                raise HTTPException(status_code=503, detail="Current Chandigarh weather unavailable")
            is_stale = refresh_failed or datetime.now(UTC) - sample["valid_at"] >= STALE_AFTER
            return {**sample, "status": "stale" if is_stale else "current"}

    return read


def create_current_weather_router(read=None) -> APIRouter:
    router = APIRouter()
    read = read or create_weather_reader()

    @router.get("/api/cities/{city_id}/weather-current")
    def get_current_weather(city_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return read(city_id)

    return router
