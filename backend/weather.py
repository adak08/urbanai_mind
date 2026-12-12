from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError


WEATHER_SAMPLE = text("""
    WITH latest AS (
        SELECT sha256, provenance FROM weather_samples WHERE city_id = :city_id
        ORDER BY retrieved_at DESC, sha256 DESC LIMIT 1
    )
    SELECT jsonb_build_object(
        'provenance', latest.provenance,
        'hours', jsonb_agg(jsonb_build_object(
            'valid_at', hours.valid_at,
            'temperature_c', hours.temperature_c,
            'humidity_percent', hours.humidity_percent,
            'precipitation_mm', hours.precipitation_mm
        ) ORDER BY hours.valid_at)
    )
    FROM latest JOIN weather_hours AS hours ON hours.sample_sha256 = latest.sha256
    GROUP BY latest.sha256, latest.provenance
""")


def create_weather_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/{city_id}/weather-sample")
    def get_weather_sample(city_id: str):
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        try:
            with engine.connect() as connection:
                sample = connection.execute(WEATHER_SAMPLE, {"city_id": city_id}).scalar_one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Historical weather sample unavailable") from None
        if sample is None:
            raise HTTPException(status_code=404, detail="Historical weather sample has not been loaded")
        return sample

    return router
