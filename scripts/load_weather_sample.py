"""Load the audited Open-Meteo ERA5-Land snapshot for Chandigarh."""

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field, FiniteFloat
from sqlalchemy import create_engine, text


SAMPLE = Path(__file__).resolve().parents[1] / "data/samples/open-meteo/chandigarh-era5-land-2025-08-10.json"
SHA256 = "04fcdb9eb73beff05241d624c722d93a17ced417e4f5693b4a0e3cf0e89faac8"
CITY = "IN-CH"
DAY = "2025-08-10"
REQUEST_LATITUDE, REQUEST_LONGITUDE = 30.7333, 76.7794
SOURCE_URL = "https://archive-api.open-meteo.com/v1/archive?" + urlencode({
    "latitude": REQUEST_LATITUDE, "longitude": REQUEST_LONGITUDE,
    "start_date": DAY, "end_date": DAY, "hourly": "temperature_2m,relative_humidity_2m,precipitation",
    "models": "era5_land", "timezone": "GMT", "temperature_unit": "celsius",
    "precipitation_unit": "mm", "cell_selection": "nearest",
})
POINTS = text("""
    WITH locations AS (
        SELECT ST_SetSRID(ST_MakePoint(:request_lon, :request_lat), 4326) AS requested,
               ST_SetSRID(ST_MakePoint(:grid_lon, :grid_lat), 4326) AS model_grid
    )
    SELECT ST_Covers(geom, requested), ST_Covers(geom, model_grid),
           ST_Distance(requested::geography, model_grid::geography)
    FROM geo_boundaries CROSS JOIN locations WHERE city_id = :city
""")
INSERT_HOURS = text("""
    INSERT INTO weather_hours (sample_sha256, valid_at, temperature_c, humidity_percent, precipitation_mm)
    SELECT :sha256, valid_at, temperature_c, humidity_percent, precipitation_mm
    FROM jsonb_to_recordset(CAST(:hours AS jsonb)) AS hour(
        valid_at timestamptz, temperature_c double precision,
        humidity_percent double precision, precipitation_mm double precision)
    ON CONFLICT (sample_sha256, valid_at) DO NOTHING
""")


class HourlyUnits(BaseModel):
    time: Literal["iso8601"]
    temperature_2m: Literal["°C"]
    relative_humidity_2m: Literal["%"]
    precipitation: Literal["mm"]


class HourlyData(BaseModel):
    time: list[str]
    temperature_2m: list[FiniteFloat | None]
    relative_humidity_2m: list[Annotated[FiniteFloat, Field(ge=0, le=100)] | None]
    precipitation: list[Annotated[FiniteFloat, Field(ge=0)] | None]


class ArchiveResponse(BaseModel):
    latitude: Annotated[FiniteFloat, Field(ge=-90, le=90)]
    longitude: Annotated[FiniteFloat, Field(ge=-180, le=180)]
    timezone: Literal["GMT"]
    utc_offset_seconds: Literal[0]
    hourly_units: HourlyUnits
    hourly: HourlyData


def normalize(raw: bytes) -> tuple[ArchiveResponse, list[dict]]:
    archive = ArchiveResponse.model_validate_json(raw)
    hourly = archive.hourly
    start = datetime.fromisoformat(DAY).replace(tzinfo=UTC)
    timestamps = [start + timedelta(hours=hour) for hour in range(24)]
    if hourly.time != [timestamp.replace(tzinfo=None).isoformat(timespec="minutes") for timestamp in timestamps]:
        raise ValueError("Expected 24 distinct consecutive UTC hours in the audited day.")
    return archive, [
        {
            "valid_at": timestamp.isoformat(),
            "temperature_c": temperature,
            "humidity_percent": humidity,
            "precipitation_mm": precipitation,
        }
        for timestamp, temperature, humidity, precipitation in zip(
            timestamps, hourly.temperature_2m, hourly.relative_humidity_2m, hourly.precipitation, strict=True,
        )
    ]


def main() -> None:
    raw = SAMPLE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("The weather snapshot does not match the audited source checksum.")
    archive, hours = normalize(raw)
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before loading the historical weather sample.")

    provenance = {
        "city_id": CITY, "source": "Open-Meteo", "model": "ERA5-Land", "source_url": SOURCE_URL,
        "license": "CC BY 4.0", "observation_kind": "historical_reanalysis_estimate",
        "retrieved_at": "2026-12-09T16:52:03Z", "sha256": SHA256,
        "sample_date_utc": DAY, "record_count": len(hours),
        "units": {"temperature_c": "°C", "humidity_percent": "%", "precipitation_mm": "mm"},
        "requested_location": {"latitude": REQUEST_LATITUDE, "longitude": REQUEST_LONGITUDE},
        "grid_center": {"latitude": archive.latitude, "longitude": archive.longitude},
    }
    engine = create_engine(database_url)
    with engine.begin() as connection:
        location = connection.execute(POINTS, {
            "city": CITY, "request_lat": REQUEST_LATITUDE, "request_lon": REQUEST_LONGITUDE,
            "grid_lat": archive.latitude, "grid_lon": archive.longitude,
        }).one_or_none()
        # The ERA5-Land grid is 0.1 degrees. The nearest centre can be outside the pilot outline.
        if location is None or not location[0] or location[2] > 8_000:
            raise ValueError("The request must be inside the pilot boundary and the model grid centre nearby.")
        provenance["grid_center_within_pilot"] = location[1]
        provenance["grid_center_distance_m"] = round(location[2])
        connection.execute(text("""
            INSERT INTO weather_samples (sha256, city_id, retrieved_at, provenance)
            VALUES (:sha256, :city, CAST(:retrieved_at AS timestamptz), CAST(:provenance AS jsonb))
            ON CONFLICT (sha256) DO NOTHING
        """), {
            "sha256": SHA256, "city": CITY, "retrieved_at": provenance["retrieved_at"],
            "provenance": json.dumps(provenance),
        })
        inserted = connection.execute(INSERT_HOURS, {"sha256": SHA256, "hours": json.dumps(hours)}).rowcount

    print(f"Chandigarh ERA5-Land: {len(hours)} UTC hours, {inserted} inserted. "
          f"Grid centre {provenance['grid_center_distance_m']} m away, inside pilot: {location[1]}.")


if __name__ == "__main__":
    main()
