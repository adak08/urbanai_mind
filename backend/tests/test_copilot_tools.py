from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.src.routes.copilot import create_copilot_router
from backend.src.schemas.copilot_tools import CityEvidence
from backend.src.agents.tools import run_city_tool


def test_copilot_preserves_source_freshness_and_rejects_unsupported_requests():
    observed = datetime.now(UTC) - timedelta(hours=2)
    reads = []

    def weather(city_id):
        reads.append(("weather", city_id))
        return {
            "source": "Synthetic weather fixture", "source_url": "https://api.open-meteo.com/v1/forecast",
            "status": "stale", "valid_at": observed, "retrieved_at": observed,
            "values": {"temperature_2m": 20.1, "relative_humidity_2m": None, "precipitation": 0, "wind_speed_10m": 6.3},
            "units": {"temperature_2m": "°C", "relative_humidity_2m": "%", "precipitation": "mm", "wind_speed_10m": "km/h"},
        }

    def pm25(city_id):
        reads.append(("pm25", city_id))
        return {
            "source": "Synthetic station fixture", "unit": "µg/m³", "stations": [{
                "name": "Fixture station", "sensor_id": 123, "source_url": "https://explore.openaq.org/locations/10914",
                "status": "unavailable", "valid_at": None, "retrieved_at": None, "concentration_ug_m3": None,
            }],
        }

    app = FastAPI()
    app.include_router(create_copilot_router(None, weather=weather, pm25=pm25))
    with TestClient(app) as client:
        def ask(message):
            response = client.post("/api/copilot/query", json={"message": message})
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            return response.json()

        answer = ask("What is the latest Chandigarh weather and PM2.5?")
        assert answer["status"] == "answered"
        assert answer["answer_kind"] == "tool_evidence"
        assert answer["model_status"] == "not_requested"
        assert reads == [("weather", "IN-CH"), ("pm25", "IN-CH")]
        weather_section, air_section = answer["sections"]
        assert weather_section["city_evidence"][0]["freshness"] == "stale"
        assert weather_section["city_evidence"][0]["kind"] == "estimated"
        assert "20.1 °C" in weather_section["answer"] and "Humidity: N/A" in weather_section["answer"]
        assert answer["tools"][1]["status"] == "insufficient_evidence"
        assert "N/A" in air_section["answer"] and not answer["map_actions"]
        for question in ("Forecast tomorrow's weather in Chandigarh", "What is the current weather in Delhi?"):
            result = ask(question)
            assert result["status"] == "insufficient_evidence" and not result["tools"], result
        assert reads == [("weather", "IN-CH"), ("pm25", "IN-CH")]
        complaint = ask("Investigate an air pollution complaint in Chandigarh")
        assert {tool["name"] for tool in complaint["tools"]} == {"get_air_quality", "get_weather"}
        assert any("require local verification" in item for item in complaint["limitations"])
        assert not ask("Investigate an air pollution complaint in Delhi")["tools"]
        mixed = ask("Forecast tomorrow's weather in Chandigarh; what is the latest PM2.5 in Chandigarh?")
        assert [tool["name"] for tool in mixed["tools"]] == ["get_air_quality"]
        assert any("requested time range" in reason for reason in mixed["limitations"])


def test_six_hour_forecast_explicitly_reports_unavailable_and_labels_cams():
    now = datetime.now(UTC)
    request = {"message": "Forecast PM2.5 in Chandigarh for the next 6 hours"}

    def reply(forecast):
        app = FastAPI()
        app.include_router(create_copilot_router(None, forecast=forecast))
        with TestClient(app) as client:
            return client.post("/api/copilot/query", json=request).json()

    missing = reply(None)
    assert missing["status"] == "insufficient_evidence"
    assert missing["tools"][0]["name"] == "forecast_pollution" and not missing["sections"][0]["city_evidence"]
    result = reply(lambda _: {"concentration_ug_m3": 60, "unit": "µg/m³", "target_at": now + timedelta(hours=6),
                              "source": "TEST CAMS fixture", "source_url": "https://example.test/forecast",
                              "retrieved_at": now})
    assert result["status"] == "answered" and "CAMS Global predicts" in result["answer"]
    assert "issue time and uncertainty are unavailable" in result["answer"]
    [evidence] = result["sections"][0]["city_evidence"]
    assert evidence["kind"] == "predicted" and "coarse model grid" in evidence["scope"]
    assert evidence["forecast"]["model"] == "cams_global"
    assert evidence["forecast"]["model_issue_at"] is None and evidence["forecast"]["station_id"] is None
    assert datetime.fromisoformat(evidence["valid_at"]) - datetime.fromisoformat(evidence["retrieved_at"]) == timedelta(hours=6)


def test_weather_tool_timeout_preserves_station_evidence():
    now = datetime.now(UTC)

    def weather(city_id):
        raise TimeoutError

    def pm25(city_id):
        return {"source": "TEST station feed", "unit": "µg/m³", "stations": [{
            "name": "TEST station", "status": "recent", "concentration_ug_m3": 18,
            "source_url": "https://example.test/station", "sensor_id": 1, "valid_at": now, "retrieved_at": now,
        }]}

    app = FastAPI()
    app.include_router(create_copilot_router(None, weather=weather, pm25=pm25))
    with TestClient(app) as client:
        result = client.post("/api/copilot/query", json={
            "message": "What is the current weather and latest PM2.5 in Chandigarh?",
        }).json()
    assert result["status"] == "answered"
    assert [tool["status"] for tool in result["tools"]] == ["unavailable", "evidence_found"]
    assert "18 µg/m³" in result["answer"]


def test_tool_scope_and_source_validation():
    with pytest.raises(ValidationError):
        run_city_tool("find_nearby_facilities", None, "IN-CH", None, None, None, None, None, [], facility_radius_m=3001)
    with pytest.raises(ValidationError):
        run_city_tool("search_incidents", None, "IN-CH", None, None, None, None, "invalid-cell", [])
    with pytest.raises(ValidationError):
        CityEvidence(source="TEST malformed", source_url="//example.test", kind="measured",
                     scope="TEST fixture", freshness="snapshot")
