import pytest
from fastapi.testclient import TestClient

from backend.src.main import create_app


@pytest.mark.parametrize(("resolution", "count"), [(8, 182), (9, 1129)])
def test_pilot_geojson(resolution, count):
    with TestClient(create_app()) as client:
        response = client.get(f"/api/cities/IN-CH/cells?resolution={resolution}")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/geo+json"
    grid = response.json()
    assert grid["type"] == "FeatureCollection"
    assert grid["boundary"]["geometry"]["type"] == "MultiPolygon"
    assert grid["bbox"] == [76.7049857, 30.664974, 76.849028, 30.7949512]
    assert grid["provenance"]["validation_status"] == "approximate_osm_pilot"
    assert len(grid["features"]) == count
    assert len({feature["id"] for feature in grid["features"]}) == count
    assert all(feature["id"] == feature["properties"]["h3_id"] for feature in grid["features"])
    assert all(feature["properties"]["resolution"] == resolution for feature in grid["features"])
    assert any(feature["properties"]["is_partial"] for feature in grid["features"])


def test_invalid_resolution_and_unknown_city():
    with TestClient(create_app()) as client:
        assert client.get("/api/cities/IN-CH/cells?resolution=7").status_code == 422
        assert client.get("/api/cities/unknown/cells").status_code == 404
