"""Weather archive application logic."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.src.repositories.weather import historical_weather

def create_weather_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/{city_id}/weather-sample")
    def get_weather_sample(city_id: str):
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        try:
            sample = historical_weather(engine, city_id)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Historical weather sample unavailable") from None
        if sample is None:
            raise HTTPException(status_code=404, detail="Historical weather sample has not been loaded")
        return sample

    return router
