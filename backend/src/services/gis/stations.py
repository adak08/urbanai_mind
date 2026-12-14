"""Describe station observations as GeoJSON features."""

from datetime import UTC, datetime

from backend.src.integrations.openaq import STALE_AFTER


def station_feature_collection(rows):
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
