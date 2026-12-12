from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from backend.openaq import STALE_AFTER


PILOT_GRID = text("""
    SELECT jsonb_build_object(
        'type', 'FeatureCollection',
        'bbox', jsonb_build_array(ST_XMin(boundary.geom), ST_YMin(boundary.geom),
                                 ST_XMax(boundary.geom), ST_YMax(boundary.geom)),
        'boundary', jsonb_build_object('type', 'Feature', 'properties', '{}'::jsonb,
                                      'geometry', ST_AsGeoJSON(boundary.geom, 15, 0)::jsonb),
        'provenance', boundary.provenance,
        'features', grid.features
    ) AS payload
    FROM geo_boundaries AS boundary
    CROSS JOIN LATERAL (
        SELECT jsonb_agg(jsonb_build_object(
            'type', 'Feature',
            'id', cell.h3_id,
            'geometry', ST_AsGeoJSON(cell.geom, 15, 0)::jsonb,
            'properties', jsonb_build_object('h3_id', cell.h3_id,
                'resolution', cell.resolution, 'is_partial', cell.is_partial)
        ) ORDER BY cell.h3_id) AS features
        FROM geo_cells AS cell
        WHERE cell.city_id = boundary.city_id AND cell.resolution = :resolution
    ) AS grid
    WHERE boundary.city_id = :city_id AND grid.features IS NOT NULL
""")


class GeoJSONResponse(JSONResponse):
    media_type = "application/geo+json"


def create_grid_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/IN-CH/station-map", response_class=GeoJSONResponse)
    def station_map():
        try:
            with engine.connect() as connection:
                rows = connection.execute(text("""
                    WITH stations AS (
                        SELECT DISTINCT ON (s.location_id) s.location_id,s.sensor_id,s.station_name,s.geom,s.archive_url,
                               r.observed_at,r.concentration_ug_m3 FROM pm25_samples s
                        JOIN pm25_readings r ON s.sha256=r.sample_sha256 WHERE s.city_id='IN-CH'
                        ORDER BY s.location_id,r.observed_at DESC,s.retrieved_at DESC,s.sha256
                    )
                    SELECT s.*,ST_X(geom) AS lon,ST_Y(geom) AS lat,w.id AS alert_id, fresh.observed_at AS newer_at,
                           fresh.value AS newer_value FROM stations s
                    LEFT JOIN LATERAL (SELECT observed_at,value FROM monitoring_pm25
                        WHERE station_id=s.location_id AND sensor_id=s.sensor_id AND observed_at>s.observed_at
                        ORDER BY observed_at DESC LIMIT 1) fresh ON true
                    LEFT JOIN LATERAL (SELECT id FROM early_warnings WHERE city_id='IN-CH' AND station_id=s.location_id
                        AND category='station_pm25_anomaly' AND status='active' AND expires_at>now()
                        ORDER BY occurred_at DESC LIMIT 1) w ON true ORDER BY s.location_id
                """)).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Station map unavailable.") from None
        if not rows:
            raise HTTPException(404, "Station observations unavailable.")
        return {"type": "FeatureCollection", "features": [
            {"type": "Feature", "id": row.location_id, "geometry": {"type": "Point", "coordinates": [row.lon, row.lat]},
             "properties": {"name": row.station_name, "category": "Station observation",
                            "value": float(row.newer_value if row.newer_at else row.concentration_ug_m3),
                            "valid_at": row.newer_at or row.observed_at,
                            "freshness": "stale" if datetime.now(UTC) - (row.newer_at or row.observed_at) >= STALE_AFTER else "recent",
                            "source_url": (
                                f"https://explore.openaq.org/locations/{row.location_id}" if row.newer_at else row.archive_url),
                            "alert_id": row.alert_id}}
            for row in rows]}

    @router.get("/api/cities/IN-CH/facilities", response_class=GeoJSONResponse)
    def get_facilities():
        try:
            with engine.connect() as connection:
                data = connection.execute(text("""
                    WITH snapshot AS (
                        SELECT * FROM facility_snapshots WHERE city_id='IN-CH'
                        ORDER BY source_at DESC, retrieved_at DESC, sha256 LIMIT 1
                    )
                    SELECT jsonb_build_object('type','FeatureCollection','source_at',s.source_at,
                        'source_url',s.source_url,'retrieved_at',s.retrieved_at,'features',
                        COALESCE((SELECT jsonb_agg(jsonb_build_object('type','Feature','id',f.osm_type||'/'||f.osm_id,
                          'geometry',ST_AsGeoJSON(f.point)::jsonb,'properties',jsonb_build_object(
                          'name',f.name,'category',f.category)) ORDER BY f.osm_type,f.osm_id)
                          FROM critical_facilities f WHERE f.snapshot_sha256=s.sha256),'[]'::jsonb))
                    FROM snapshot s
                """)).scalar_one_or_none()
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
            with engine.connect() as connection:
                grid = connection.execute(
                    PILOT_GRID, {"city_id": city_id, "resolution": resolution}
                ).scalar_one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Pilot grid unavailable") from None

        if grid is None:
            raise HTTPException(status_code=404, detail="Load the Chandigarh pilot grid first")
        return grid

    return router
