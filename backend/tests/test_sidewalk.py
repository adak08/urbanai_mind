from collections import Counter

from fastapi.testclient import TestClient

from backend.src.main import create_app


def test_historical_sample_contains_only_public_fields():
    with TestClient(create_app()) as client:
        response = client.get("/api/cities/IN-CH/sidewalk-sample")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/geo+json"
    sample = response.json()
    assert sample["provenance"]["observation_kind"] == "historical_street_imagery_label"
    assert sample["provenance"]["region_id"] == 18
    features = sample["features"]
    assert len(features) == len({feature["id"] for feature in features}) == 47
    assert Counter(f["properties"]["source_correct"] for f in features) == {True: 20, False: 10, None: 17}
    for feature in features:
        assert feature["geometry"]["type"] == "Point"
        longitude, latitude = feature["geometry"]["coordinates"]
        assert 76.80 < longitude < 76.82 and 30.71 < latitude < 30.73
        assert set(feature["properties"]) == {
            "label_id", "label_type", "label_created_at", "image_capture_month",
            "imagery_provider", "source_correct", "agree_count", "disagree_count", "unsure_count",
        }


def test_sidewalk_sample_unknown_city():
    with TestClient(create_app()) as client:
        assert client.get("/api/cities/unknown/sidewalk-sample").status_code == 404
