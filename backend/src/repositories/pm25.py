"""Pm25 application logic."""

from sqlalchemy import text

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


def station_samples(engine, city_id, sample_day):
    with engine.connect() as connection:
        return connection.execute(STATION_SAMPLES, {"city_id": city_id, "sample_day": sample_day}).mappings().all()
