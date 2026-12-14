from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.src.routes.current_pm25 import create_current_pm25_router
from backend.src.services.environment import current_pm25
from backend.src.config.settings import read_root_env
from backend.src.main import create_app


URL = "/api/cities/IN-CH/pm25-current"


def test_latest_station_preview_disabled_by_default(monkeypatch):
    root = read_root_env()
    root.pop("ENABLE_LOCAL_PM25_SAMPLE", None)
    monkeypatch.setattr("backend.src.config.settings.read_root_env", lambda: root)
    monkeypatch.delenv("ENABLE_LOCAL_PM25_SAMPLE", raising=False)
    assert TestClient(create_app()).get(URL).status_code == 404


def test_current_pm25_retains_last_reading_on_a_partial_outage(monkeypatch):
    clock = 1000
    calls = []
    valid_at = datetime.now(UTC) - timedelta(minutes=15)
    old_at = valid_at - timedelta(hours=3)

    def fetch(station, api_key):
        assert api_key == "fixture-key"
        calls.append(station.location_id)
        if station.location_id == 10914:
            if len(calls) > 2:
                raise TimeoutError
            return "recent", 0, valid_at
        return "stale", 35, old_at

    monkeypatch.setattr(current_pm25, "fetch_latest", fetch)
    monkeypatch.setattr(current_pm25, "monotonic", lambda: clock)
    app = FastAPI()
    app.include_router(create_current_pm25_router("fixture-key"))

    with TestClient(app) as client:
        first = client.get(URL)
        assert first.status_code == 200
        assert first.headers["cache-control"] == "no-store"
        assert "fixture-key" not in first.text
        assert client.get("/api/cities/IN-DL/pm25-current").status_code == 404
        sector_25, sector_53 = first.json()["stations"]
        assert sector_25["status"] == "recent"
        assert sector_25["concentration_ug_m3"] == 0
        assert sector_53["status"] == "stale"
        assert client.get(URL).json() == first.json()
        assert calls == [10914, 278418]

        clock += 600
        sector_25, sector_53 = client.get(URL).json()["stations"]
        assert sector_25["status"] == sector_53["status"] == "stale"
        assert sector_25["concentration_ug_m3"] == 0
        assert datetime.fromisoformat(sector_25["valid_at"]) == valid_at
        assert calls == [10914, 278418, 10914, 278418]


def test_current_pm25_is_unavailable_without_a_key(monkeypatch):
    def unexpected_fetch(*_args):
        raise AssertionError("The route tried to fetch without a key.")

    monkeypatch.setattr(current_pm25, "fetch_latest", unexpected_fetch)
    app = FastAPI()
    app.include_router(create_current_pm25_router(""))
    with TestClient(app) as client:
        result = client.get(URL)
    assert result.status_code == 200
    assert all(
        station["status"] == "unavailable" and station["concentration_ug_m3"] is None
        for station in result.json()["stations"]
    )
