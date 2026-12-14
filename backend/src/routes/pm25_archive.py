"""Pm25 archive application logic."""

from datetime import date
from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.src.repositories.pm25 import station_samples

def create_pm25_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/{city_id}/pm25-sample")
    def get_pm25_sample(city_id: str, sample_day: date = date(2025, 8, 10)):
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")
        try:
            stations = station_samples(engine, city_id, sample_day)
        except (SQLAlchemyError, OSError):
            raise HTTPException(status_code=503, detail="Archived air-quality sample unavailable") from None
        if not stations:
            raise HTTPException(status_code=404, detail="Archived air-quality sample has not been loaded")
        return {
            "city_id": city_id,
            "source": "CPCC / CPCB, via OpenAQ",
            "observation_kind": "archived_station_measurement",
            "timezone": "Asia/Kolkata",
            "unit": "µg/m³",
            "timestamp_spacing_minutes": 15,
            "averaging_period_minutes": None,
            "quality_flags_available": False,
            "stations": [dict(station) for station in stations],
        }

    return router
