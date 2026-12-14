"""Sidewalk application logic."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.utils.geojson import GeoJSONResponse

from backend.src.repositories.sidewalk import historical_sidewalk

def create_sidewalk_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/{city_id}/sidewalk-sample", response_class=GeoJSONResponse)
    def get_sidewalk_sample(city_id: str):
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        try:
            sample = historical_sidewalk(engine, city_id)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Historical sidewalk sample unavailable") from None

        if sample is None:
            raise HTTPException(status_code=404, detail="Historical sidewalk sample has not been loaded")
        return sample

    return router
