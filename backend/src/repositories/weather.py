"""Weather application logic."""

from sqlalchemy import text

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


def historical_weather(engine, city_id):
    with engine.connect() as connection:
        return connection.execute(WEATHER_SAMPLE, {"city_id": city_id}).scalar_one_or_none()
