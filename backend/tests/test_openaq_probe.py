from datetime import UTC, datetime, timedelta

import pytest

from backend.src.integrations.openaq import PM25_UNIT, validate_latest
from backend.src.models.stations import STATIONS


@pytest.fixture
def openaq_fixture():
    # Synthetic API payload for probe validation; never loaded into the app.
    station = STATIONS[0]
    location_id, sensor_id = int(station.location_id), int(station.sensor_id)
    coordinates = {"latitude": float(station.latitude), "longitude": float(station.longitude)}
    metadata = [{
        "id": location_id, "country": {"code": "IN"}, "provider": {"name": "CPCB"},
        "coordinates": coordinates.copy(),
        "sensors": [{"id": sensor_id, "parameter": {"id": 2, "name": "pm25", "units": PM25_UNIT}}],
    }]
    latest = [{
        "locationsId": location_id, "sensorsId": sensor_id, "coordinates": coordinates.copy(),
        "datetime": {"utc": "2025-08-10T12:00:00Z"}, "value": 12.3,
    }]
    return station, metadata, latest, datetime(2025, 8, 10, 12, 30, tzinfo=UTC)


def test_probe_distinguishes_recent_stale_and_missing(openaq_fixture):
    station, metadata, latest, now = openaq_fixture
    assert validate_latest(station, metadata, latest, now)[0] == "recent"
    assert validate_latest(station, metadata, latest, now + timedelta(minutes=90))[0] == "stale"
    latest[0]["sensorsId"] = 1
    assert validate_latest(station, metadata, latest, now) == ("unavailable", None, None)


def test_probe_rejects_changed_units(openaq_fixture):
    station, metadata, latest, now = openaq_fixture
    metadata[0]["sensors"][0]["parameter"]["units"] = "AQI"
    with pytest.raises(ValueError, match="units"):
        validate_latest(station, metadata, latest, now)


def test_probe_rejects_a_measurement_from_another_location(openaq_fixture):
    station, metadata, latest, now = openaq_fixture
    latest[0]["coordinates"]["latitude"] += 0.1
    with pytest.raises(ValueError, match="station location"):
        validate_latest(station, metadata, latest, now)


def test_probe_rejects_future_measurement(openaq_fixture):
    station, metadata, latest, now = openaq_fixture
    with pytest.raises(ValueError, match="timestamp"):
        validate_latest(station, metadata, latest, now - timedelta(hours=1))
