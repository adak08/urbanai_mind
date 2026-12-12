"""Coarse CAMS fallback. Predicted concentrations are separate from station observations."""

from datetime import UTC, datetime, timedelta
from http.client import HTTPException as HTTPClientError
from typing import Annotated, Literal
from urllib.parse import urlencode
from urllib.request import urlopen

from fastapi import HTTPException
from pydantic import BaseModel, Field, FiniteFloat

from backend.current_weather import LATITUDE, LONGITUDE


SOURCE_URL = "https://open-meteo.com/en/docs/air-quality-api"
FORECAST_URL = "https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode({
    "latitude": LATITUDE, "longitude": LONGITUDE, "hourly": "pm2_5", "domains": "cams_global",
    "timeformat": "unixtime", "timezone": "GMT", "forecast_days": 2, "cell_selection": "nearest",
})


class Concentrations(BaseModel):
    time: Annotated[list[int], Field(min_length=7, max_length=48)]
    pm2_5: list[Annotated[FiniteFloat, Field(ge=0)] | None]


class CamsPayload(BaseModel):
    latitude: Annotated[FiniteFloat, Field(ge=-90, le=90)]
    longitude: Annotated[FiniteFloat, Field(ge=-180, le=180)]
    utc_offset_seconds: Literal[0]
    hourly_units: dict[str, str]
    hourly: Concentrations


def forecast_pollution(city_id: str) -> dict:
    if city_id != "IN-CH":
        raise HTTPException(404, "Pilot city not found.")
    try:
        with urlopen(FORECAST_URL, timeout=4) as response:
            result = CamsPayload.model_validate_json(response.read(32768))
        if abs(result.latitude - LATITUDE) > 0.6 or abs(result.longitude - LONGITUDE) > 0.6:
            raise ValueError("Unexpected model-grid location.")
        if result.hourly_units.get("pm2_5") not in ("μg/m³", "µg/m³") or result.hourly_units.get("time") != "unixtime":
            raise ValueError("Unexpected forecast units.")
        if any(right - left != 3600 for left, right in zip(result.hourly.time, result.hourly.time[1:])):
            raise ValueError("Missing or duplicate forecast times.")
        values = dict(zip(result.hourly.time, result.hourly.pm2_5, strict=True))
        retrieved_at = datetime.now(UTC)
        reference = retrieved_at.replace(minute=0, second=0, microsecond=0)
        target = reference + timedelta(hours=6)
        value = values.get(int(target.timestamp()))
        if value is None:
            raise ValueError("Provider did not return a six-hour-ahead value.")
    except (OSError, HTTPClientError, ValueError):
        raise HTTPException(503, "CAMS PM2.5 forecast unavailable.") from None
    return {
        "city_id": city_id, "kind": "external_model_forecast", "source": "CAMS Global via Open-Meteo",
        "source_url": SOURCE_URL, "retrieved_at": retrieved_at, "reference_at": reference, "target_at": target,
        "model_issue_at": None, "uncertainty": None, "concentration_ug_m3": value, "unit": "µg/m³",
        "model": "cams_global", "model_grid": {"latitude": result.latitude, "longitude": result.longitude},
        "site": "Chandigarh pilot reference point",
    }
