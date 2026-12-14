from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.src.routes.current_weather import create_current_weather_router
from backend.src.schemas.weather_provider import ForecastResponse
from backend.src.services.environment import current_weather


URL = "/api/cities/IN-CH/weather-current"


def model_response(age_minutes):
    return ForecastResponse.model_validate({
        "latitude": 30.75,
        "longitude": 76.75,
        "utc_offset_seconds": 0,
        "current_units": {
            "time": "unixtime", "interval": "seconds", "temperature_2m": "°C",
            "relative_humidity_2m": "%", "wind_speed_10m": "km/h", "precipitation": "mm",
        },
        "current": {
            "time": int((datetime.now(UTC) - timedelta(minutes=age_minutes)).timestamp()),
            "interval": 900, "temperature_2m": 16.5, "relative_humidity_2m": None,
            "precipitation": 0.0, "wind_speed_10m": 4.3,
        },
    })


def test_current_weather_caches_then_keeps_last_snapshot_on_failure(monkeypatch):
    calls = 0
    clock = 1000
    model = model_response(5)

    def fetch():
        nonlocal calls
        calls += 1
        if calls > 1:
            raise TimeoutError
        return model

    app = FastAPI()
    monkeypatch.setattr(current_weather, "monotonic", lambda: clock)
    monkeypatch.setattr(current_weather, "fetch_weather", fetch)
    app.include_router(create_current_weather_router())

    with TestClient(app) as client:
        first = client.get(URL)
        assert first.status_code == 200
        assert first.headers["cache-control"] == "no-store"
        data = first.json()
        assert data["status"] == "current"
        assert data["observation_kind"] == "current_weather_model_estimate"
        assert data["requested_location"] == {"latitude": 30.7333, "longitude": 76.7794}
        assert data["interval_seconds"] == 900
        assert data["values"]["relative_humidity_2m"] is None
        assert data["values"]["precipitation"] == 0.0
        assert client.get(URL).json() == data
        assert client.get("/api/cities/IN-DL/weather-current").status_code == 404
        assert calls == 1

        clock += 900
        stale = client.get(URL)
        assert stale.status_code == 200
        assert stale.json() == {**data, "status": "stale"}
        assert client.get(URL).json() == stale.json()
        assert calls == 2


def test_current_weather_without_valid_sample_returns_unavailable(monkeypatch):
    app = FastAPI()
    monkeypatch.setattr(current_weather, "fetch_weather", lambda: model_response(-5))
    app.include_router(create_current_weather_router())
    with TestClient(app) as client:
        assert client.get(URL).status_code == 503


def test_current_weather_labels_an_old_source_timestamp_stale(monkeypatch):
    app = FastAPI()
    monkeypatch.setattr(current_weather, "fetch_weather", lambda: model_response(60))
    app.include_router(create_current_weather_router())
    with TestClient(app) as client:
        result = client.get(URL)
    assert result.status_code == 200
    assert result.json()["status"] == "stale"
