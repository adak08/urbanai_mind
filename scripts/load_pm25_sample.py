"""Load the two validated local OpenAQ archive snapshots into PostgreSQL."""

import json
import os

from sqlalchemy import create_engine, text

from audit_openaq_sample import DAY, STATIONS, read_samples


ARCHIVE = "https://openaq-data-archive.s3.amazonaws.com/records/csv.gz"
INSERT_SAMPLE = text("""
    INSERT INTO pm25_samples (sha256, city_id, local_day, location_id, sensor_id, station_name,
                              geom, retrieved_at, archive_url)
    SELECT :sha256, city_id, :local_day, :location_id, :sensor_id, :name,
           station.geom, :retrieved_at, :url
    FROM geo_boundaries AS boundary
    CROSS JOIN (SELECT ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) AS geom) AS station
    WHERE city_id = 'IN-CH' AND ST_Covers(boundary.geom, station.geom)
    ON CONFLICT (sha256) DO NOTHING
""")
INSERT_READINGS = text("""
    INSERT INTO pm25_readings (sample_sha256, observed_at, concentration_ug_m3)
    SELECT :sha256, observed_at, concentration_ug_m3
    FROM jsonb_to_recordset(CAST(:readings AS jsonb))
         AS reading(observed_at timestamptz, concentration_ug_m3 numeric)
    ON CONFLICT (sample_sha256, observed_at) DO NOTHING
""")


def main() -> None:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before loading the Chandigarh PM2.5 sample.")

    validated = [(station, read_samples(station)) for station in STATIONS]
    results = []
    with create_engine(database_url).begin() as connection:
        for station, readings in validated:
            location = station.location_id
            date_suffix = DAY.strftime("%Y%m%d")
            connection.execute(INSERT_SAMPLE, {
                "sha256": station.sha256, "local_day": DAY.date(), "location_id": int(location),
                "sensor_id": int(station.sensor_id), "name": station.name,
                "lon": float(station.longitude), "lat": float(station.latitude),
                "retrieved_at": "2026-12-09T16:57:20Z",
                "url": f"{ARCHIVE}/locationid={location}/year={DAY:%Y}/month={DAY:%m}/location-{location}-{date_suffix}.csv.gz",
            })
            available = connection.execute(text("""
                SELECT EXISTS (
                    SELECT 1 FROM pm25_samples AS sample JOIN geo_boundaries AS boundary USING (city_id)
                    WHERE sample.sha256 = :sha256 AND ST_Covers(boundary.geom, sample.geom)
                )
            """), {"sha256": station.sha256}).scalar_one()
            if not available:
                raise ValueError(f"OpenAQ location {location} is outside the loaded Chandigarh pilot boundary, or the boundary is missing.")
            rows = [
                {"observed_at": timestamp.isoformat(), "concentration_ug_m3": str(value)}
                for timestamp, value in readings.items()
            ]
            inserted = connection.execute(INSERT_READINGS, {
                "sha256": station.sha256, "readings": json.dumps(rows),
            }).rowcount
            results.append(f"OpenAQ station {location}: {len(rows)} source readings, {inserted} inserted.")

    print("\n".join(results))


if __name__ == "__main__":
    main()
