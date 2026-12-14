import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.src.config.settings import read_root_env
from backend.src.main import create_app
from backend.src.routes.pm25_archive import create_pm25_router


def test_pm25_preview_disabled_by_default(monkeypatch):
    root = read_root_env()
    root.pop("ENABLE_LOCAL_PM25_SAMPLE", None)
    monkeypatch.setattr("backend.src.config.settings.read_root_env", lambda: root)
    monkeypatch.delenv("ENABLE_LOCAL_PM25_SAMPLE", raising=False)
    with TestClient(create_app()) as client:
        assert client.get("/api/cities/IN-CH/pm25-sample").status_code == 404


def test_pm25_preview_reports_connection_timeout():
    class OfflineDatabase:
        def connect(self):
            raise TimeoutError

    app = FastAPI()
    app.include_router(create_pm25_router(OfflineDatabase()))
    with TestClient(app) as client:
        assert client.get("/api/cities/IN-CH/pm25-sample").status_code == 503


@pytest.mark.skipif(
    os.environ.get("ENABLE_LOCAL_PM25_SAMPLE") != "1",
    reason="The local PM2.5 archive must be loaded and enabled for this integration test.",
)
def test_pm25_preview_preserves_source_values_and_empty_slots():
    with TestClient(create_app()) as client:
        response = client.get("/api/cities/IN-CH/pm25-sample")
        assert client.get("/api/cities/IN-DL/pm25-sample").status_code == 404

    assert response.status_code == 200
    payload = response.json()
    assert payload["timezone"] == "Asia/Kolkata"
    assert payload["observation_kind"] == "archived_station_measurement"
    assert payload["averaging_period_minutes"] is None
    assert payload["quality_flags_available"] is False
    sector_25, sector_53 = payload["stations"]
    for station, location_id, sensor_id, present in [
        (sector_25, 10914, 12235976, 91),
        (sector_53, 278418, 12237008, 68),
    ]:
        assert station["local_day"] == "2025-08-10"
        assert station["location_id"] == location_id
        assert station["sensor_id"] == sensor_id
        assert station["reading_count"] == present
        assert len(station["slots"]) == 96
        assert sum(slot["concentration_ug_m3"] is None for slot in station["slots"]) == 96 - present
        assert station["slots"][0] == {"observed_at": "2025-08-09T18:30:00Z", "concentration_ug_m3": None}
    assert sector_25["slots"][3] == {"observed_at": "2025-08-09T19:15:00Z", "concentration_ug_m3": 28.61}
    assert sector_53["slots"][27] == {"observed_at": "2025-08-10T01:15:00Z", "concentration_ug_m3": 29.0}
