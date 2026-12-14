"""Grid application logic."""

from typing import Annotated
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.services.gis.stations import station_feature_collection

from backend.src.utils.geojson import GeoJSONResponse
from backend.src.repositories.grid import station_rows, facility_geojson, pilot_grid

def create_grid_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/IN-CH/station-map", response_class=GeoJSONResponse)
    def station_map():
        try:
            rows = station_rows(engine)
        except SQLAlchemyError:
            raise HTTPException(503, "Station map unavailable.") from None
        if not rows:
            raise HTTPException(404, "Station observations unavailable.")
        return station_feature_collection(rows)

    @router.get("/api/cities/IN-CH/facilities", response_class=GeoJSONResponse)
    def get_facilities():
        try:
            data = facility_geojson(engine)
        except SQLAlchemyError:
            raise HTTPException(503, "Facility inventory unavailable.") from None
        if data is None:
            raise HTTPException(404, "Facility snapshot unavailable.")
        return data

    @router.get("/api/cities/{city_id}/cells", response_class=GeoJSONResponse)
    def get_cells(city_id: str, resolution: Annotated[int, Query(ge=8, le=9)] = 8):
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        try:
            grid = pilot_grid(engine, city_id, resolution)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Pilot grid unavailable") from None

        if grid is None:
            raise HTTPException(status_code=404, detail="Load the Chandigarh pilot grid first")
        return grid

    return router
