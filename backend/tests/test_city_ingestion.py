"""Synthetic fixtures for reviewed ingestion and development-format guards."""

from io import BytesIO
from types import SimpleNamespace

from openpyxl import Workbook
from sqlalchemy import text

from backend.src.schemas.ingestion_formats import Extraction, Mapping, MappingHint
from backend.src.services.ingestion.formats import extract_rows
from backend.tests.test_reports import reporting


def test_reviewed_ingestion_preserves_bounds_provenance_and_retries(reporting, monkeypatch):
    client, auth, engine = reporting
    prefix = "/api/admin/city-ingestion"
    public = "/api/cities/IN-CH/profile"
    source = {"source_key": "test-profile", "category": "demographics", "title": "SYNTHETIC TEST",
              "publisher": "TEST", "source_url": "https://example.org/test", "rights": "Synthetic fixture",
              "coverage": "Test-only sample"}
    assert client.post(f"{prefix}/sources", headers=auth["official"], json=source).status_code == 403
    assert client.post(f"{prefix}/sources", headers=auth["admin"], json=source).status_code == 201
    path = f"{prefix}/sources/test-profile/snapshots?format_name=csv"
    content = b"id,name,metric,value,unit,x,y\n1,Synthetic point,Population,,people,76.7794,30.7333\n"
    files = {"file": ("fixture.csv", content, "text/csv")}
    staged = client.post(path, headers=auth["admin"], files=files)
    assert staged.status_code == 201, staged.text
    token = staged.json()["snapshot_id"]
    assert client.post(path, headers=auth["admin"], files=files).json()["snapshot_id"] == token
    assert client.get(public).json()["sources"] == []
    mapping = Mapping(external_id="id", label="name", metric="metric", value="value", unit="unit", longitude="x", latitude="y")
    monkeypatch.setattr("backend.src.services.ingestion.preview.load_copilot_model", lambda: SimpleNamespace(_generate=lambda *_: MappingHint(mapping=mapping)))
    endpoint = f"{prefix}/snapshots/{token}"
    preview = client.get(f"{endpoint}/preview?assist=1", headers=auth["admin"]).json()
    assert preview["row_count"] == 1 and preview["assistance"] == "suggested"
    review = {"approved": True, "note": "Synthetic review", "mapping": mapping.model_dump()}
    assert client.post(f"{endpoint}/review", headers=auth["official"], json=review).status_code == 403
    result = client.post(f"{endpoint}/review", headers=auth["admin"], json=review)
    assert result.status_code == 200, result.text
    assert client.post(f"{endpoint}/review", headers=auth["admin"], json=review).status_code == 200
    [record] = client.get(f"{public}/records?category=demographics").json()["records"]
    assert record["value"] is None and record["geometry"]["coordinates"] == [76.7794, 30.7333]
    with engine.connect() as connection:
        cell = connection.execute(text("""SELECT h3_id FROM geo_cells WHERE city_id='IN-CH'
            AND ST_Covers(geom, ST_SetSRID(ST_MakePoint(76.7794,30.7333),4326))""")).scalar_one()
    assert client.get(f"{public}/records?category=demographics&cell={cell}").json()["records"] == [record]
    details = client.get(f"{public}/cells/{cell}")
    assert details.status_code == 200, details.text
    categories = {entry["category"]: entry for entry in details.json()["categories"]}
    assert categories["demographics"]["records"] == 1 and categories["demographics"]["status"] == "available"
    assert categories["water_quality"]["records"] is None and categories["water_quality"]["status"] == "unavailable"
    invalid = client.post(path, headers=auth["admin"], files={"file": ("outside.csv", content.replace(b"76.7794", b"11"))})
    rejection = client.post(f"{prefix}/snapshots/{invalid.json()['snapshot_id']}/review", headers=auth["admin"], json=review)
    assert rejection.status_code == 422
    assert client.post(f"{prefix}/snapshots/{invalid.json()['snapshot_id']}/reject", headers=auth["admin"],
                       json={"note": "Outside the boundary"}).json()["status"] == "rejected"
    retry = client.post(path, headers=auth["admin"], files={"file": ("outside.csv", content.replace(b"76.7794", b"11"))})
    assert retry.json() == invalid.json()
    assert client.get(f"{prefix}/sources", headers=auth["admin"]).json()[0]["last_status"] == "rejected"
    assert client.get(f"{public}/records?category=demographics").json()["records"] == [record]
    reply = client.post("/api/copilot/query", json={"message": "Show Chandigarh census population"})
    assert reply.status_code == 200 and "Synthetic point" in reply.json()["answer"]
    reply = client.post("/api/copilot/query", json={"message": "Show mapped roads and census population in this cell.",
                                                   "context": {"selected_cell_id": cell}})
    assert reply.status_code == 200, reply.text
    assert "Synthetic point" in reply.json()["answer"] and "Roads: N/A" in reply.json()["answer"]


def test_xlsx_and_geojson_rows_retain_values_and_geometry():
    workbook = Workbook()
    workbook.active.append(["Name", "Value"])
    workbook.active.append(["Synthetic", 0])
    stream = BytesIO()
    workbook.save(stream)
    [row] = extract_rows(stream.getvalue(), "xlsx", Extraction())
    assert row["Value"] == 0
    [row] = extract_rows(b'{"type":"FeatureCollection","features":[{"type":"Feature","id":"test-id","properties":null,"geometry":{"type":"Point","coordinates":[76.77,30.73]}}]}', "json", Extraction())
    assert row["geometry"]["coordinates"] == [76.77, 30.73]
    assert row["id"] == "test-id"


def test_scheduled_refresh_stages_and_throttles_without_publishing(reporting, monkeypatch):
    _, _, engine = reporting
    from backend.src.schemas.city_ingestion import Source
    from backend.src.services.ingestion.city_ingestion import register
    from backend.src.services.ingestion.source_refresh import refresh_sources

    with engine.begin() as connection:
        register(connection, Source(source_key="test-osm-refresh", category="roads", title="Synthetic OSM fixture",
                                    publisher="TEST", source_url="https://example.org/test", rights="Test",
                                    coverage="Test", refresh_days=7), adapter="osm-infrastructure")
    payload = (b'{"osm3s":{"timestamp_osm_base":"2026-12-12T00:00:00Z"},"elements":[{"type":"way","id":42,'
               b'"tags":{"highway":"primary"},"geometry":[{"lon":76.77,"lat":30.73},{"lon":76.771,"lat":30.731}]}]}')
    monkeypatch.setattr("backend.src.services.ingestion.source_refresh.build_opener", lambda *_: SimpleNamespace(open=lambda *_, **__: BytesIO(payload)))
    assert refresh_sources(engine, source_key="test-osm-refresh") == {"staged": 1, "unchanged": 0, "failed": 0}
    assert refresh_sources(engine, source_key="test-osm-refresh") == {"staged": 0, "unchanged": 0, "failed": 0}
    with engine.begin() as connection:
        connection.execute(text("UPDATE city_ingestion_sources SET last_checked_at=now()-interval '8 days' WHERE source_key='test-osm-refresh'"))
    payload = payload.replace(b"2026-12-12", b"2026-12-13")
    assert refresh_sources(engine, source_key="test-osm-refresh") == {"staged": 0, "unchanged": 1, "failed": 0}
    with engine.connect() as connection:
        row = connection.execute(text("SELECT active_snapshot,last_status FROM city_ingestion_sources WHERE source_key='test-osm-refresh'")).one()
        assert row.active_snapshot is None and row.last_status == "awaiting_review"
        assert connection.execute(text("SELECT count(*) FROM city_ingestion_snapshots WHERE source_key='test-osm-refresh'")).scalar_one() == 1
