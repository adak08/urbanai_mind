import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.src.main import create_app
from scripts.load_weather_sample import SAMPLE, normalize


def test_chandigarh_weather_sample_preserves_provenance_units_and_missing_values():
    with TestClient(create_app()) as client:
        response = client.get("/api/cities/IN-CH/weather-sample")
        assert client.get("/api/cities/IN-DL/weather-sample").status_code == 404

    assert response.status_code == 200
    payload = response.json()
    provenance = payload["provenance"]
    assert provenance["city_id"] == "IN-CH"
    assert provenance["observation_kind"] == "historical_reanalysis_estimate"
    assert provenance["requested_location"] == {"latitude": 30.7333, "longitude": 76.7794}
    assert provenance["grid_center"] == {"latitude": 30.700005, "longitude": 76.80002}
    assert provenance["units"] == {"temperature_c": "°C", "humidity_percent": "%", "precipitation_mm": "mm"}
    assert len(payload["hours"]) == provenance["record_count"] == 24
    assert payload["hours"][0]["temperature_c"] == 24.8
    assert payload["hours"][0]["humidity_percent"] == 98
    assert all(hour["precipitation_mm"] is None for hour in payload["hours"])
    start = datetime(2025, 8, 10, tzinfo=UTC)
    assert [datetime.fromisoformat(hour["valid_at"]) for hour in payload["hours"]] == [
        start + timedelta(hours=hour) for hour in range(24)
    ]


@pytest.mark.parametrize("field", ["time", "temperature_2m"])
def test_normalization_rejects_misaligned_hourly_arrays(field):
    data = json.loads(SAMPLE.read_bytes())
    data["hourly"][field].pop()
    with pytest.raises(ValueError):
        normalize(json.dumps(data).encode("utf-8"))
