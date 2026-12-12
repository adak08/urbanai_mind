from datetime import date

from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError


STATION_SAMPLES = text("""
    SELECT sample.location_id, sample.sensor_id, sample.station_name, sample.local_day,
           ST_Y(sample.geom) AS latitude, ST_X(sample.geom) AS longitude,
           sample.retrieved_at, sample.archive_url, sample.sha256,
           count(reading.observed_at) AS reading_count,
           jsonb_agg(jsonb_build_object(
               'observed_at', to_char(slot.at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
               'concentration_ug_m3', reading.concentration_ug_m3
           ) ORDER BY slot.at) AS slots
    FROM pm25_samples AS sample
    CROSS JOIN LATERAL generate_series(
        sample.local_day::timestamp AT TIME ZONE 'Asia/Kolkata',
        (sample.local_day::timestamp AT TIME ZONE 'Asia/Kolkata') + interval '23 hours 45 minutes',
        interval '15 minutes'
    ) AS slot(at)
    LEFT JOIN pm25_readings AS reading
        ON reading.sample_sha256 = sample.sha256 AND reading.observed_at = slot.at
    WHERE sample.city_id = :city_id AND sample.local_day = :sample_day
    GROUP BY sample.sha256
    ORDER BY sample.local_day DESC, sample.location_id, sample.sensor_id
""")


def create_pm25_router(engine: Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/{city_id}/pm25-sample")
    def get_pm25_sample(city_id: str, sample_day: date = date(2025, 8, 10)):
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")
        try:
            with engine.connect() as connection:
                stations = connection.execute(STATION_SAMPLES, {"city_id": city_id, "sample_day": sample_day}).mappings().all()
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
