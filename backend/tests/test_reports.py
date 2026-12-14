import os
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from importlib import import_module
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, text

from backend.src.integrations import cloudinary as cloudinary_photos
from backend.src.routes.copilot import create_copilot_router
from backend.src.routes.early_warnings import create_early_warnings_router
from backend.src.routes.maintenance import create_maintenance_router
from backend.src.services.authorization.tokens import encode_report_token
from backend.src.services.reporting.embeddings import MODEL_VERSION
from backend.src.services.reporting.similarity import concept_similarity, infrastructure_concepts
from backend.src.routes.reports import create_reports_router
from scripts import provision_report_access

TEST_SIGNING_KEY = b"\x83" * 32


@pytest.fixture(scope="module")
def reporting():
    # Keep all synthetic accounts and complaints in a disposable test schema.
    url = os.environ["DATABASE_URL"]
    schema = f"report_test_{uuid4().hex}"
    admin = create_engine(url)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def select_schema(connection, _record):
        cursor = connection.cursor()
        cursor.execute(f"SET search_path TO {schema}, public")
        cursor.close()
        connection.commit()

    try:
        headers = {}
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE geo_boundaries (LIKE public.geo_boundaries INCLUDING ALL)"))
            connection.execute(text("CREATE TABLE geo_cells (LIKE public.geo_cells INCLUDING ALL)"))
            connection.execute(text("INSERT INTO geo_boundaries SELECT * FROM public.geo_boundaries WHERE city_id = 'IN-CH'"))
            connection.execute(text("INSERT INTO geo_cells SELECT * FROM public.geo_cells WHERE city_id = 'IN-CH' AND resolution = 9"))
            with Operations.context(MigrationContext.configure(connection)):
                for revision in (
                    "0005_add_pm25_sample",
                    "0006_add_citizen_reports", "0007_report_gps", "0008_report_photos",
                    "0009_report_reviews", "0010_cloudinary_report_photos",
                    "0011_nearby_report_index",
                    "0012_incident_links",
                    "0013_inspection_priority",
                    "0015_document_admin",
                    "0016_copilot_conversations",
                    "0017_facilities",
                    "0018_early_warnings",
                    "0019_maintenance",
                    "0020_infrastructure_warnings",
                    "0021_warning_review",
                    "0022_copilot_threads",
                    "0023_maintenance_feedback",
                    "0024_warning_operations",
                    "0025_report_monitor_events",
                    "0026_investigation_audit",
                    "0027_station_averaging",
                    "0028_city_ingestion",
                    "0029_city_refresh_checks",
                    "0030_standalone_incidents",
                    "0031_account_security",
                    "0032_account_notifications",
                ):
                    import_module(f"backend.migrations.versions.{revision}").upgrade()
            for name, role in [("owner", "citizen"), ("other", "citizen"), ("nearby", "citizen"), ("incident", "citizen"), ("inspection", "citizen"), ("official", "official"), ("expired", "citizen"), ("admin", "admin")]:
                account = uuid4()
                expiry = datetime.now(UTC) + timedelta(days=-1 if name == "expired" else 1)
                token = encode_report_token(account, expiry, TEST_SIGNING_KEY)
                headers[name] = {"Authorization": f"Bearer {token}"}
                connection.execute(text("INSERT INTO report_accounts VALUES (:account, :role)"), {"account": account, "role": role})
                connection.execute(text("""
                    INSERT INTO report_access_tokens VALUES (
                        :digest, :account, now() + interval '1 day'
                    )
                """), {"digest": sha256(token.encode()).hexdigest(), "account": account})
        app = FastAPI()
        from backend.src.routes.accounts import create_account_router
        from backend.src.routes.account_oauth import create_oauth_router
        app.include_router(create_account_router(engine, TEST_SIGNING_KEY))
        app.include_router(create_oauth_router(engine))
        app.include_router(create_reports_router(engine, TEST_SIGNING_KEY))
        app.include_router(create_copilot_router(engine, signing_key=TEST_SIGNING_KEY))
        app.include_router(create_maintenance_router(engine, TEST_SIGNING_KEY))
        app.include_router(create_early_warnings_router(engine, TEST_SIGNING_KEY))
        from backend.src.routes.city_profile import create_city_profile_router

        app.include_router(create_city_profile_router(engine, TEST_SIGNING_KEY))
        with TestClient(app) as client:
            yield client, headers, engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


def submit(client, credentials, payload, key=None):
    headers = {**credentials, "Idempotency-Key": str(key or uuid4())}
    return client.post("/api/reports", headers=headers, json=payload)


def test_copilot_cell_follow_up_and_report_authorization(reporting):
    client, auth, engine = reporting
    with engine.connect() as connection:
        cell = connection.execute(text("""
            SELECT h3_id FROM geo_cells WHERE city_id = 'IN-CH' AND resolution = 9 AND NOT is_partial
            ORDER BY ST_Distance(geom, ST_SetSRID(ST_MakePoint(76.7794, 30.7333), 4326))
            LIMIT 1
        """)).scalar_one()

    def ask(message, credentials=None, **context):
        result = client.post("/api/copilot/query", headers=credentials, json={"message": message, "context": context})
        assert result.status_code == 200, result.text
        return result.json()

    result = ask("Summarize this cell", selected_cell_id=cell)
    assert result["status"] == "answered"
    assert result["map_actions"] == [{"type": "select_cell", "resolution": 9, "cell_ids": [cell]}]
    neighbours = ask("What about its neighbours?", previous_cell_id=cell)
    highlight = neighbours["map_actions"][1]
    assert highlight["type"] == "highlight_features"
    assert 1 <= len(highlight["cell_ids"]) <= 6 and cell not in highlight["cell_ids"]
    assert ask("Summarize this cell", selected_cell_id="890000000000000")["map_actions"] == []
    assert ask("What are its neighbours?")["status"] == "insufficient_evidence"
    assert ask("How many verified incidents?", auth["other"])["tools"][0]["status"] == "restricted"
    assert ask("How many verified incidents?")["tools"][0]["status"] == "restricted"
    assert ask("What are my reports?", auth["official"])["tools"][0]["status"] == "restricted"
    assert ask("What are my reports?", auth["other"])["status"] == "answered"
    verified = ask("Compare verified incidents in this cell with its neighbours", auth["official"], selected_cell_id=cell)
    assert verified["status"] == "answered", verified
    assert [item["name"] for item in verified["tools"]] == ["get_neighbouring_cells", "search_incidents"]
    assert all(neighbour in verified["sections"][1]["answer"] for neighbour in highlight["cell_ids"])
    assert ask("Show the inspection priority queue", auth["official"])["status"] == "answered"
    combined = ask("Compare verified infrastructure problems in this cell with its neighbors, and explain which incidents should be inspected first?",
                   auth["official"], selected_cell_id=cell)
    assert combined["status"] == "answered"
    assert {item["name"] for item in combined["tools"]} == {
        "get_neighbouring_cells", "search_incidents", "get_inspection_priority",
    }
    detector = ask("Detect road damage", auth["official"])
    assert detector["tools"][0]["name"] == "detect_road_damage" and detector["status"] == "insufficient_evidence"
    assert client.post("/api/copilot/query", headers=auth["expired"], json={"message": "What are my reports?"}).status_code == 401


def test_copilot_history_is_persistent_scoped_and_redacted(reporting):
    client, auth, _ = reporting
    query = "/api/copilot/query"
    first = client.post(query, headers=auth["owner"], json={
        "message": "What are my reports?", "context": {"remember": True},
    })
    assert first.status_code == 200, first.text
    conversation_id = first.json()["conversation_id"]
    history_url = f"/api/copilot/conversations/{conversation_id}"
    history = client.get(history_url, headers=auth["owner"])
    assert history.status_code == 200
    turn, = history.json()["turns"]
    assert turn["question"] == "Private or restricted query" and turn["answer"] is None
    assert turn["investigation_id"] == first.json()["investigation_id"]
    assert client.get(history_url, headers=auth["other"]).status_code == 404
    assert client.delete(history_url, headers=auth["owner"]).status_code == 204
    assert client.get(history_url, headers=auth["owner"]).status_code == 404

    session = {"X-Copilot-Session": "a" * 43}
    public = client.post(query, headers=session, json={"message": "What is PM2.5?", "context": {"remember": True}})
    assert public.status_code == 200, public.text
    conversation_id = public.json()["conversation_id"]
    client.post(query, headers=session, json={"message": "Show full cells", "context": {"conversation_id": conversation_id}}).raise_for_status()
    follow_up = {"message": "What is its current level in Chandigarh?", "context": {"conversation_id": conversation_id}}
    result = client.post(query, headers=session, json=follow_up)
    assert result.json()["tools"][0]["name"] == "get_air_quality"
    assert client.post(query, headers={"X-Copilot-Session": "b" * 43}, json=follow_up).status_code == 404


def test_copilot_stream_thread_list_rename_and_regenerate(reporting):
    client, auth, _ = reporting
    query = "/api/copilot/query"
    question = "Show full cells"
    with client.stream("POST", query + "/stream", headers=auth["owner"],
                       json={"message": question, "context": {"remember": True}}) as response:
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
        assert response.headers["content-type"].startswith("text/event-stream")
    assert events[0]["type"] == "stage" and any(event.get("label") == "Verifying evidence" for event in events)
    agent_events = [(event["agent"], event["status"]) for event in events if event["type"] == "agent"]
    assert agent_events[0:2] == [("supervisor", "running"), ("supervisor", "complete")]
    assert {agent for agent, _status in agent_events} == {"supervisor", "geospatial", "urban_data", "verification"}
    assert agent_events[-2:] == [("verification", "running"), ("verification", "complete")]
    result = events[-1]["result"]
    assert "".join(event["text"] for event in events if event["type"] == "delta") == result["answer"]
    assert result["map_actions"] == [{"type": "set_filter", "filter": "full"}]
    thread = result["conversation_id"]
    base = "/api/copilot/conversations"
    assert any(row["conversation_id"] == thread and row["title"] == question
               for row in client.get(base, headers=auth["owner"]).json())
    assert all(row["conversation_id"] != thread for row in client.get(base, headers=auth["other"]).json())
    assert client.patch(base + "/" + thread, headers=auth["other"], json={"title": "Forbidden"}).status_code == 404
    assert client.patch(base + "/" + thread, headers=auth["owner"], json={"title": "Grid review"}).status_code == 204
    renewed = client.post(query, headers=auth["owner"],
                          json={"message": question, "regenerate": True, "context": {"conversation_id": thread}})
    assert renewed.status_code == 200, renewed.text
    history = client.get(base + "/" + thread, headers=auth["owner"]).json()
    assert history["title"] == "Grid review" and len(history["turns"]) == 1
    assert history["turns"][0]["investigation_id"] == renewed.json()["investigation_id"]


def test_citizen_can_submit_a_private_report_and_only_owner_and_official_can_read_it(reporting):
    client, auth, _ = reporting
    key = uuid4()
    payload = {
        "description": "TEST FIXTURE: damaged footpath",
        "category": "damaged_footpath",
        "observed_at": "2025-08-10T13:00:00+05:30",
        "location": {"latitude": 30.7333, "longitude": 76.7794, "confirmed": True},
    }
    assert submit(client, {}, payload).status_code == 401
    assert submit(client, auth["expired"], payload).status_code == 401
    assert submit(client, auth["official"], payload).status_code == 403
    response = submit(client, auth["owner"], payload, key)
    assert response.status_code == 201, response.text
    report = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert report["status"] == "submitted"
    assert report["verification_status"] == "unverified"
    assert report["privacy_status"] == "private"
    assert report["location"] == {"latitude": 30.7333, "longitude": 76.7794, "source": "manual_pin"}
    assert len(report["h3_id"]) == 15

    replay = submit(client, auth["owner"], payload, key)
    assert replay.status_code == 200
    assert replay.json()["id"] == report["id"]
    assert submit(client, auth["owner"], {**payload, "description": "TEST FIXTURE: changed"}, key).status_code == 409
    detail = f"/api/reports/{report['id']}"
    assert client.get(detail, headers=auth["owner"]).json() == report
    assert client.get(detail, headers=auth["official"]).json() == report
    assert client.get(detail, headers=auth["other"]).status_code == 404
    assert client.get("/api/me/reports", headers=auth["owner"]).json() == [report]
    assert client.get("/api/me/reports", headers=auth["other"]).json() == []
    assert client.get("/api/me/reports", headers=auth["official"]).status_code == 403
    assert client.get("/api/reports", headers=auth["owner"]).status_code == 403
    assert client.get("/api/reports", headers=auth["official"]).json() == [report]


@pytest.mark.parametrize("extra", [
    {"location": {"latitude": 30.7333, "longitude": 76.7794, "confirmed": False}},
    {"location": {"latitude": 30.7333, "longitude": 76.7794, "confirmed": 1}},
    {"location": {"latitude": 30.6942, "longitude": 76.8606, "confirmed": True}},
    {"observed_at": "2099-01-01T00:00:00Z"},
    {"verification_status": "verified"},
])
def test_rejects_unsafe_or_invalid_report_input(reporting, extra):
    client, auth, _ = reporting
    assert submit(client, auth["owner"], {"description": "TEST FIXTURE", **extra}).status_code == 422


def test_confirmed_gps_preserves_accuracy_and_requires_it(reporting):
    client, auth, _ = reporting
    pin = {"latitude": 30.7333, "longitude": 76.7794, "confirmed": True, "source": "gps"}
    assert submit(client, auth["owner"], {"description": "TEST GPS FIXTURE", "location": pin}).status_code == 422
    response = submit(client, auth["owner"], {
        "description": "TEST GPS FIXTURE", "location": {**pin, "accuracy_m": 18.6},
    })
    assert response.status_code == 201, response.text
    assert response.json()["location"]["source"] == "gps"
    assert response.json()["location_accuracy_m"] == 18.6


def test_photo_is_normalized_private_and_idempotent(reporting):
    client, auth, _ = reporting
    image = Image.new("RGB", (20, 20), "blue")
    original = BytesIO()
    original_metadata = Image.Exif()
    original_metadata[270] = "SYNTHETIC PRIVATE EXIF FIXTURE"
    image.save(original, format="JPEG", exif=original_metadata)
    content = original.getvalue()
    headers = {**auth["owner"], "Idempotency-Key": str(uuid4())}
    payload = {"report": json.dumps({"description": "TEST PRIVATE PHOTO FIXTURE"})}

    def upload(data, mime):
        return client.post(
            "/api/reports/with-photo", headers=headers, data=payload, files={"photo": ("test.jpg", data, mime)},
        )

    assert upload(content, "image/png").status_code == 422
    assert upload(b"x" * (4 * 1024 * 1024 + 1), "image/jpeg").status_code == 413
    response = upload(content, "image/jpeg")
    assert response.status_code == 201, response.text
    assert response.json()["has_photo"] is True
    replay = upload(content, "image/jpeg")
    assert replay.status_code == 200
    assert replay.json()["id"] == response.json()["id"]
    different_photo = BytesIO()
    Image.new("RGB", (20, 20), "red").save(different_photo, format="PNG")
    assert upload(different_photo.getvalue(), "image/png").status_code == 409

    url = f"/api/reports/{response.json()['id']}/photo"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=auth["other"]).status_code == 404
    owner = client.get(url, headers=auth["owner"])
    assert owner.status_code == 200
    assert owner.headers["Content-Type"] == "image/jpeg"
    assert owner.headers["Cache-Control"] == "private, no-store"
    assert client.get(url, headers=auth["official"]).content == owner.content
    with Image.open(BytesIO(owner.content)) as stored:
        assert stored.format == "JPEG"
        assert not stored.getexif()


def test_official_reviews_are_authorized_and_audited_once(reporting):
    client, auth, engine = reporting
    response = submit(client, auth["owner"], {"description": "TEST OFFICIAL REVIEW FIXTURE"})
    assert response.status_code == 201, response.text
    report_id = response.json()["id"]
    url = f"/api/reports/{report_id}/review"
    decision = {"expected_status": "unverified", "decision": "needs_information", "reason": "Please confirm the crossing."}
    assert client.patch(url, headers=auth["owner"], json=decision).status_code == 403
    assert client.patch(url, headers=auth["official"], json={**decision, "reason": ""}).status_code == 422
    review = client.patch(url, headers=auth["official"], json=decision)
    assert review.status_code == 200, review.text
    assert review.json()["verification_status"] == "needs_information"
    assert review.json()["status"] == "submitted"
    assert review.json()["review_reason"] == decision["reason"]
    assert client.patch(url, headers=auth["official"], json=decision).status_code == 409

    final = {"expected_status": "needs_information", "decision": "verified", "reason": "Location reviewed."}
    review = client.patch(url, headers=auth["official"], json=final)
    assert review.status_code == 200, review.text
    assert review.json()["verification_status"] == "verified"
    assert client.patch(url, headers=auth["official"], json=final).status_code == 409
    assert client.get(f"/api/reports/{report_id}", headers=auth["owner"]).json()["review_reason"] == final["reason"]
    assert client.get(f"/api/reports/{report_id}", headers=auth["other"]).status_code == 404
    with engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT previous_status, decision, role
            FROM report_reviews JOIN report_accounts ON report_accounts.id = official_id
            WHERE report_id = CAST(:id AS uuid) ORDER BY report_reviews.id
        """), {"id": report_id}).all()
    assert rows == [("unverified", "needs_information", "official"), ("needs_information", "verified", "official")]


def test_cloudinary_photos_keep_private_access_and_database_references(reporting, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    _, auth, engine = reporting
    assets = {}
    signed_downloads = []

    def mock_upload(file, **options):
        assert options["type"] == "authenticated"
        assert options["resource_type"] == "image"
        assert options["overwrite"] is False
        public_id = options["public_id"]
        if not assets:
            assets[public_id] = file.read()
            # Simulate a cloud upload that committed before its response was lost.
            raise TimeoutError
        assert public_id in assets
        return {"existing": True}

    def mock_download(url, *, timeout):
        target = urlsplit(url)
        fields = parse_qs(target.query)
        assert target.scheme == "https"
        assert target.hostname == "api.cloudinary.com"
        assert target.path == "/v1_1/urbanmind-test/image/download"
        assert fields["type"] == ["authenticated"]
        assert fields["format"] == ["jpg"]
        assert fields["expires_at"]
        assert fields["signature"]
        assert timeout == 4
        key = fields["public_id"][0]
        signed_downloads.append(key)
        return BytesIO(assets[key])

    monkeypatch.setattr(cloudinary_photos, "upload", mock_upload)
    monkeypatch.setattr(cloudinary_photos, "urlopen", mock_download)
    storage = cloudinary_photos.CloudinaryPhotos("urbanmind-test", "synthetic-key", "synthetic-secret")
    app = FastAPI()
    app.include_router(create_reports_router(engine, TEST_SIGNING_KEY, photo_storage="cloudinary", cloudinary_photos=storage))
    photo = BytesIO()
    Image.new("RGB", (20, 20), "yellow").save(photo, format="PNG")
    headers = {**auth["owner"], "Idempotency-Key": str(uuid4())}
    description = "TEST CLOUDINARY PHOTO FIXTURE"
    args = {
        "headers": headers,
        "data": {"report": json.dumps({"description": description})},
        "files": {"photo": ("test.png", photo.getvalue(), "image/png")},
    }
    with TestClient(app) as client:
        assert client.post("/api/reports/with-photo", **args).status_code == 503
        assert all(item["description"] != description for item in client.get("/api/me/reports", headers=auth["owner"]).json())
        result = client.post("/api/reports/with-photo", **args)
        assert result.status_code == 201, result.text
        assert result.json()["has_photo"] is True
        report_id = result.json()["id"]
        assert client.post("/api/reports/with-photo", **args).status_code == 200
        url = f"/api/reports/{report_id}/photo"
        assert len(signed_downloads) == 1
        assert client.get(url, headers=auth["other"]).status_code == 404
        assert len(signed_downloads) == 1
        stored = client.get(url, headers=auth["official"])
        assert stored.status_code == 200
        assert stored.headers["cache-control"] == "private, no-store"
        assert stored.content == next(iter(assets.values()))
        assets[next(iter(assets))] = b"changed-stored-content"
        assert client.get(url, headers=auth["owner"]).status_code == 503

    with engine.connect() as connection:
        row = connection.execute(text("""
            SELECT content, cloudinary_cloud_name, cloudinary_public_id
            FROM report_photos WHERE report_id = CAST(:report_id AS uuid)
        """), {"report_id": report_id}).one()
    assert row == (None, "urbanmind-test", next(iter(assets)))


def test_report_cell_counts_are_official_only_and_follow_the_latest_review(reporting):
    client, auth, engine = reporting
    url = "/api/cities/IN-CH/report-cell-counts"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=auth["owner"]).status_code == 403
    assert client.get("/api/cities/IN-DL/report-cell-counts", headers=auth["official"]).status_code == 404

    baseline = client.get(url, headers=auth["official"])
    assert baseline.status_code == 200
    assert baseline.headers["cache-control"] == "no-store"
    before = baseline.json()
    assert before["resolution"] == 9

    pin = {"latitude": 30.7333, "longitude": 76.7794, "confirmed": True}
    payload = {"description": "TEST MAP COUNT FIXTURE", "location": pin}
    key = uuid4()
    report = submit(client, auth["owner"], payload, key).json()
    assert submit(client, auth["owner"], payload, key).status_code == 200
    assert submit(client, auth["owner"], {"description": "TEST MAP FIXTURE UNPINNED"}).status_code == 201
    legacy = submit(client, auth["owner"], {**payload, "description": "TEST MAP FIXTURE RETIRED CELL"}).json()
    with engine.begin() as connection:
        connection.execute(text("""
            UPDATE citizen_reports SET h3_id = 'affffffffffffff' WHERE id = CAST(:id AS uuid)
        """), {"id": legacy["id"]})

    after = client.get(url, headers=auth["official"]).json()
    assert after["mapped_reports"] == before["mapped_reports"] + 1
    assert after["reports_without_pins"] == before["reports_without_pins"] + 1
    assert after["reports_outside_current_grid"] == before["reports_outside_current_grid"] + 1
    h3_id = report["h3_id"]
    old_cell = next((cell for cell in before["cells"] if cell["h3_id"] == h3_id), {})
    selected = next(cell for cell in after["cells"] if cell["h3_id"] == h3_id)
    assert set(selected) == {"h3_id", "total", "unverified", "needs_information", "verified", "rejected", "peak_priority"}
    assert selected["total"] == old_cell.get("total", 0) + 1
    assert selected["unverified"] == old_cell.get("unverified", 0) + 1

    review = client.patch(f"/api/reports/{report['id']}/review", headers=auth["official"], json={
        "expected_status": "unverified", "decision": "verified", "reason": "TEST MAP FIXTURE REVIEW",
    })
    assert review.status_code == 200
    refreshed = client.get(url, headers=auth["official"])
    assert "TEST MAP" not in refreshed.text
    assert report["id"] not in refreshed.text
    cell = next(item for item in refreshed.json()["cells"] if item["h3_id"] == h3_id)
    assert cell == {**selected, "unverified": selected["unverified"] - 1, "verified": selected["verified"] + 1}


def test_nearby_candidates_use_exact_distance_across_h3_cells(reporting):
    client, auth, engine = reporting
    with engine.connect() as connection:
        first, adjacent = connection.execute(text("""
            WITH points AS (
                SELECT step, ST_SetSRID(ST_MakePoint(76.7794 + step * 0.00005, 30.7333), 4326) geom
                FROM generate_series(-200, 200) AS series(step)
            ), cells AS (
                SELECT points.step, ST_X(points.geom) longitude, cell.h3_id FROM points
                CROSS JOIN LATERAL (
                    SELECT h3_id FROM geo_cells WHERE ST_Covers(geo_cells.geom, points.geom) ORDER BY h3_id LIMIT 1
                ) AS cell
            )
            SELECT first.longitude, next.longitude
            FROM cells AS first JOIN cells AS next ON next.step = first.step + 1 AND next.h3_id <> first.h3_id
            ORDER BY first.step LIMIT 1
        """)).one()

    def add(label, longitude=None, category="broken_streetlight"):
        payload = {"description": f"TEST NEARBY FIXTURE {label}", "category": category}
        if longitude is not None:
            payload["location"] = {"latitude": 30.7333, "longitude": longitude, "confirmed": True}
        response = submit(client, auth["nearby"], payload)
        assert response.status_code == 201, response.text
        return response.json()

    source = add("source", first)
    nearest = add("nearest", first)
    across = add("across", adjacent)
    rejected = add("rejected", first)
    add("different category", first, "pothole")
    add("too far", first + 0.001)
    unpinned = add("no pin")
    uncategorized = add("other category", first, "other")
    assert across["h3_id"] != source["h3_id"]
    result = client.patch(f"/api/reports/{rejected['id']}/review", headers=auth["official"], json={
        "expected_status": "unverified", "decision": "rejected", "reason": "TEST NEARBY FIXTURE REVIEW",
    })
    assert result.status_code == 200, result.text

    endpoint = f"/api/reports/{source['id']}/nearby"
    assert client.get(endpoint).status_code == 401
    assert client.get(endpoint, headers=auth["nearby"]).status_code == 403
    assert client.get(f"/api/reports/{uuid4()}/nearby", headers=auth["official"]).status_code == 404
    result = client.get(endpoint, headers=auth["official"])
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "no-store"
    body = result.json()
    assert body["eligibility"] == "eligible"
    assert body["report"]["id"] == source["id"]
    assert body["radius_m"] == 20
    assert [row["id"] for row in body["candidates"]] == [nearest["id"], across["id"]]
    assert body["candidates"][0]["distance_m"] == 0
    assert 0 < body["candidates"][1]["distance_m"] < body["radius_m"]
    assert all("user_id" not in row for row in body["candidates"])

    for report, reason in ((unpinned, "missing_pin"), (uncategorized, "missing_category"), (rejected, "inactive")):
        unavailable = client.get(f"/api/reports/{report['id']}/nearby", headers=auth["official"]).json()
        assert unavailable["eligibility"] == reason
        assert unavailable["candidates"] == []


def test_nearby_report_embedding_evidence_keeps_official_spatial_shortlist(reporting):
    client, auth, engine = reporting
    locations = (76.77940, 76.77944, 76.78140)
    reports = []
    for index, longitude in enumerate(locations):
        result = submit(client, auth["inspection"], {
            "description": f"TEST multilingual fixture {index}",
            "category": "garbage",
            "location": {"latitude": 30.7333, "longitude": longitude, "confirmed": True},
        })
        assert result.status_code == 201, result.text
        reports.append(result.json())

    calls = []

    def evidence(source, candidates):
        calls.append((source, candidates))
        return [{"model_version": MODEL_VERSION, "cosine": -0.2}]

    route = f"/api/reports/{reports[0]['id']}/nearby"
    app = FastAPI()
    app.include_router(create_reports_router(engine, TEST_SIGNING_KEY, report_embedder=SimpleNamespace(evidence=evidence)))
    with TestClient(app) as api:
        assert api.get(route, headers=auth["owner"]).status_code == 403
        assert not calls
        result = api.get(route, headers=auth["official"])
    assert result.status_code == 200, result.text
    assert calls == [(reports[0]["description"], [reports[1]["description"]])]
    candidate, = result.json()["candidates"]
    assert candidate["id"] == reports[1]["id"]
    assert candidate["embedding"] == {"model_version": MODEL_VERSION, "cosine": -0.2}
    fallback = client.get(route, headers=auth["official"]).json()
    assert fallback["candidates"][0]["embedding"] is None


def test_report_concepts_handle_paraphrases_and_missing_evidence():
    source = infrastructure_concepts("A pot-hole in the street near the junction")
    assert concept_similarity(source, "A crater in the road near the intersection") == {
        "method": "infrastructure_concepts_v1",
        "score": 1.0,
        "shared_concepts": ["intersection", "pothole", "road"],
    }
    assert concept_similarity(source, "Please help")["score"] is None
    assert concept_similarity(source, "Rubbish")["score"] == 0


def test_official_incident_links_and_unlinks_are_audited_and_preserve_reports(reporting):
    client, auth, engine = reporting

    def new_report(description, longitude):
        result = submit(client, auth["incident"], {
            "description": f"TEST INCIDENT FIXTURE {description}", "category": "pothole",
            "location": {"latitude": 30.74, "longitude": longitude, "confirmed": True},
        })
        assert result.status_code == 201, result.text
        return result.json()

    def compare(report):
        result = client.get(f"/api/reports/{report['id']}/nearby", headers=auth["official"])
        assert result.status_code == 200, result.text
        return result.json()

    def link(source, candidate, key=None, **changes):
        return client.patch(f"/api/reports/{source['id']}/incident", headers={
            **auth["official"], "Idempotency-Key": str(key or uuid4()),
        }, json={
            "action": "link", "expected_version": 0, "candidate_id": candidate["id"],
            "expected_candidate_version": 0, "reason": "TEST same visible road defect", **changes,
        })

    source = new_report("A pothole on the street", 76.7820)
    candidate = new_report("A crater in the road", 76.78204)
    third = new_report("Another pothole in the road", 76.78207)
    fourth = new_report("Another crater in the road", 76.78208)
    far = new_report("A faraway pothole", 76.783)
    matching = next(row for row in compare(source)["candidates"] if row["id"] == candidate["id"])
    assert matching["similarity"]["score"] == 1.0
    assert matching["similarity"]["shared_concepts"] == ["pothole", "road"]

    url = f"/api/reports/{source['id']}/incident"
    headers = {"Idempotency-Key": str(uuid4())}
    unlink = {"action": "unlink", "expected_version": 1, "reason": "TEST separate defect confirmed"}
    assert client.patch(url, headers=headers, json=unlink).status_code == 401
    assert client.patch(url, headers={**headers, **auth["incident"]}, json=unlink).status_code == 403
    assert link(source, source).status_code == 422
    assert link(source, candidate, reason="  ").status_code == 422
    assert link(source, far).status_code == 409
    assert compare(source)["report"]["incident_id"] is None

    key = uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: link(source, candidate, key).status_code, range(2)))
    assert statuses == [204, 204]
    initial = compare(source)
    incident_id = initial["report"]["incident_id"]
    assert incident_id != source["id"]
    assert compare(candidate)["report"]["incident_id"] == incident_id
    assert len(initial["recent_incident_events"]) == 1
    assert initial["recent_incident_events"][0]["reason"] == "TEST same visible road defect"
    assert link(source, candidate, key, reason="TEST changed payload").status_code == 409
    assert link(source, third).status_code == 409
    assert link(third, fourth).status_code == 204
    assert link(source, third, expected_version=1, expected_candidate_version=1).status_code == 409

    undo_headers = {**auth["official"], "Idempotency-Key": str(uuid4())}
    assert client.patch(url, headers=undo_headers, json=unlink).status_code == 204
    assert client.patch(url, headers=undo_headers, json=unlink).status_code == 204
    assert link(source, candidate, key).status_code == 204
    after = compare(source)
    assert after["report"]["incident_id"] is None
    assert after["report"]["incident_version"] == 2
    assert compare(candidate)["report"]["incident_id"] == incident_id
    assert [row["action"] for row in after["recent_incident_events"]] == ["unlink", "link"]
    assert after["recent_incident_events"][0]["previous_incident_id"] == incident_id
    assert after["recent_incident_events"][0]["official_id"]
    assert client.get(f"/api/reports/{source['id']}", headers=auth["incident"]).json() == source
    assert client.get(f"/api/reports/{candidate['id']}", headers=auth["incident"]).json() == candidate
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM incidents")).scalar_one() == 2
        assert connection.execute(text("SELECT count(*) FROM incident_link_events")).scalar_one() == 3


def test_inspection_priority_uses_reviewed_factors_and_current_incident_membership(reporting):
    client, auth, engine = reporting
    official = auth["official"]
    queue = "/api/cities/IN-CH/inspection-priority"
    assert client.get(queue, headers=auth["owner"]).status_code == 403
    assert client.get("/api/me/access").status_code == 401
    for name, role in (("owner", "citizen"), ("official", "official"), ("admin", "admin")):
        access = client.get("/api/me/access", headers=auth[name])
        assert access.json() == {"role": role} and access.headers["cache-control"] == "private, no-store"

    def create_report(longitude):
        response = submit(client, auth["inspection"], {
            "description": "TEST inspection evidence fixture",
            "category": "pothole",
            "location": {"latitude": 30.7333, "longitude": longitude, "confirmed": True},
        })
        assert response.status_code == 201, response.text
        return response.json()["id"]

    first, second = create_report(76.7794), create_report(76.77945)
    payload = {
        "severity": "high", "reason": "TEST documented route blockage", "facility_status": "identified",
        "facility_name": "TEST clinic", "facility_source": "TEST fixture source",
        "facility_latitude": 30.7333, "facility_longitude": 76.7794,
    }
    url = f"/api/reports/{first}/inspection-review"
    request_headers = {**official, "Idempotency-Key": str(uuid4())}
    assert client.post(url, headers={**request_headers, **auth["owner"]}, json=payload).status_code == 403
    assert client.post(url, headers=request_headers, json=payload).status_code == 409
    for report_id in (first, second):
        result = client.patch(f"/api/reports/{report_id}/review", headers=official, json={
            "expected_status": "unverified", "decision": "verified", "reason": "TEST verified condition",
        })
        assert result.status_code == 200, result.text

    def relevant_rows():
        response = client.get(queue, headers=official)
        assert response.status_code == 200, response.text
        return [row for row in response.json() if row["report_id"] in (first, second)]

    assert {item["report_id"] for item in relevant_rows() if item["score"] is None} == {first, second}
    cell = client.get(f"/api/reports/{first}", headers=official).json()["h3_id"]
    filtered = client.get(queue, headers=official, params={"cell": cell, "category": "pothole"})
    assert {row["report_id"] for row in filtered.json()} == {first, second}
    assert client.get(queue, headers=official, params={"cell": cell, "category": "waterlogging"}).json() == []
    assert client.get(queue, headers=official, params={"cell": "890000000000000"}).status_code == 404
    assert client.post(url, headers=request_headers, json={**payload, "facility_latitude": 31}).status_code == 422
    assert client.post(url, headers=request_headers, json={**payload, "facility_latitude": None}).status_code == 422
    for _ in range(2):
        result = client.post(url, headers=request_headers, json=payload)
        assert result.status_code == 204, result.text
    assert client.post(url, headers=request_headers, json={**payload, "severity": "low"}).status_code == 409

    with engine.begin() as connection:
        assert connection.execute(text("SELECT count(*) FROM inspection_reviews WHERE report_id = :id"), {"id": first}).scalar_one() == 1
        connection.execute(text("UPDATE citizen_reports SET submitted_at = now() - interval '30 days' WHERE id = :id"), {"id": second})
    assert relevant_rows()[0]["score"] == 85
    second_review = client.post(f"/api/reports/{second}/inspection-review", headers={
        **official, "Idempotency-Key": str(uuid4()),
    }, json={
        "severity": "moderate", "reason": "TEST reviewed road use", "facility_status": "none_within_500m",
        "facility_source": "TEST coverage source",
    })
    assert second_review.status_code == 204, second_review.text
    assert [row["score"] for row in relevant_rows()] == [85, 55]

    decision_url = f"/api/reports/{first}/incident"
    link = client.patch(decision_url, headers={**official, "Idempotency-Key": str(uuid4())}, json={
        "action": "link", "candidate_id": second, "expected_version": 0,
        "expected_candidate_version": 0, "reason": "TEST confirmed same defect",
    })
    assert link.status_code == 204, link.text
    ranked, = relevant_rows()
    assert ranked["score"] == 100
    assert ranked["report_id"] == first
    assert ranked["facility_distance_m"] == 0
    assert ranked["facility_source"] == payload["facility_source"]
    assert ranked["incident_id"]
    unlink = client.patch(decision_url, headers={**official, "Idempotency-Key": str(uuid4())}, json={
        "action": "unlink", "expected_version": 1, "reason": "TEST identified distinct defects",
    })
    assert unlink.status_code == 204, unlink.text
    assert [row["score"] for row in relevant_rows()] == [85, 55]


def test_verified_standalone_report_can_enter_maintenance(reporting):
    client, auth, _ = reporting
    official = auth["official"]
    response = submit(client, auth["owner"], {
        "description": "TEST standalone incident fixture", "category": "pothole",
        "location": {"latitude": 30.7333, "longitude": 76.7794, "confirmed": True},
    })
    assert response.status_code == 201
    report_id = response.json()["id"]
    route = f"/api/reports/{report_id}/incident"
    payload = {"action": "create", "expected_version": 0, "reason": "TEST distinct field-verified issue"}
    request = {**official, "Idempotency-Key": str(uuid4())}
    assert client.patch(route, json=payload, headers=auth["owner"] | {"Idempotency-Key": str(uuid4())}).status_code == 403
    assert client.patch(route, json=payload, headers=request).status_code == 409
    assert client.patch(f"/api/reports/{report_id}/review", headers=official, json={
        "expected_status": "unverified", "decision": "verified", "reason": "TEST physical condition reviewed",
    }).status_code == 200
    for _ in range(2):
        result = client.patch(route, json=payload, headers=request)
        assert result.status_code == 204, result.text
    compared = client.get(f"/api/reports/{report_id}/nearby", headers=official).json()
    incident = compared["report"]["incident_id"]
    assert incident and [event["action"] for event in compared["recent_incident_events"]] == ["create"]
    draft = client.get(f"/api/maintenance/incidents/{incident}/draft", headers=official)
    assert draft.status_code == 200, draft.text
    task = client.post("/api/maintenance/tasks", headers=official, json={
        "incident_id": incident, "human_approved": True, "reason": "TEST approval",
    })
    assert task.status_code == 201, task.text
    unlink = client.patch(route, headers={**official, "Idempotency-Key": str(uuid4())}, json={
        "action": "unlink", "expected_version": 1, "reason": "TEST protect assigned evidence",
    })
    assert unlink.status_code == 409


def test_text_only_report_and_account_rate_limit(reporting):
    client, auth, _ = reporting
    payload = {"description": "TEST FIXTURE: text-only report"}
    for _ in range(10):
        response = submit(client, auth["other"], payload)
        assert response.status_code == 201, response.text
        assert response.json()["location"] is None
        assert response.json()["h3_id"] is None
    blocked = submit(client, auth["other"], payload)
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "600"


def test_local_provisioning_reissues_access_for_the_same_account(reporting, monkeypatch, tmp_path):
    client, _, engine = reporting
    monkeypatch.setattr(provision_report_access, "create_engine", lambda _url: engine)
    path = tmp_path / ".env.report-citizen.local"
    try:
        provision_report_access.issue_token("citizen", "unused-test-url", path, TEST_SIGNING_KEY)
        first = dict(line.split("=", 1) for line in path.read_text(encoding="ascii").splitlines())
        provision_report_access.issue_token("citizen", "unused-test-url", path, TEST_SIGNING_KEY)
        second = dict(line.split("=", 1) for line in path.read_text(encoding="ascii").splitlines())
        assert first["REPORT_ACCOUNT_ID"] == second["REPORT_ACCOUNT_ID"]
        assert first["REPORT_ACCESS_TOKEN"] != second["REPORT_ACCESS_TOKEN"]
        report_headers = {"Authorization": f"Bearer {second['REPORT_ACCESS_TOKEN']}"}
        response = client.get("/api/me/reports", headers=report_headers)
        assert response.status_code == 200
        assert response.json() == []
        with pytest.raises(ValueError, match="does not match"):
            provision_report_access.issue_token("official", "unused-test-url", path, TEST_SIGNING_KEY)
    finally:
        path.unlink(missing_ok=True)


def test_concurrent_retries_store_one_report(reporting):
    client, auth, _ = reporting
    key = uuid4()
    payload = {"description": "TEST FIXTURE: concurrent retry"}

    def submit_same_report(_attempt):
        return submit(client, auth["owner"], payload, key)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit_same_report, range(4)))
    assert sorted(response.status_code for response in results) == [200, 200, 200, 201]
    assert len({response.json()["id"] for response in results}) == 1


def test_jwt_requires_valid_signature_claims_and_database_registration(reporting):
    client, auth, engine = reporting
    registered = auth["owner"]["Authorization"].split(" ", 1)[1]
    # Read a synthetic fixture token to derive variants that should be denied.
    claims = jwt.decode(registered, options={"verify_signature": False})
    account_id = claims["sub"]
    token_variants = [
        ("different signing key", jwt.encode(claims, b"\x84" * 32, algorithm="HS256")),
        ("wrong audience", jwt.encode({**claims, "aud": "another-api"}, TEST_SIGNING_KEY, algorithm="HS256")),
        ("wrong issuer", jwt.encode({**claims, "iss": "another-issuer"}, TEST_SIGNING_KEY, algorithm="HS256")),
        ("unsupported algorithm", jwt.encode(claims, TEST_SIGNING_KEY * 2, algorithm="HS384")),
        ("missing expiry", jwt.encode({k: v for k, v in claims.items() if k != "exp"}, TEST_SIGNING_KEY, algorithm="HS256")),
        ("mismatched subject", jwt.encode({**claims, "sub": str(uuid4())}, TEST_SIGNING_KEY, algorithm="HS256")),
    ]
    with engine.begin() as connection:
        for _, token in token_variants:
            connection.execute(text("""
                INSERT INTO report_access_tokens (token_sha256, account_id, expires_at)
                VALUES (:digest, CAST(:account_id AS uuid), now() + interval '1 day')
            """), {"digest": sha256(token.encode()).hexdigest(), "account_id": account_id})

    for reason, token in token_variants:
        result = client.get("/api/me/reports", headers={"Authorization": f"Bearer {token}"})
        assert result.status_code == 401, reason
    unregistered = jwt.encode({**claims, "jti": str(uuid4())}, TEST_SIGNING_KEY, algorithm="HS256")
    assert client.get("/api/me/reports", headers={"Authorization": f"Bearer {unregistered}"}).status_code == 401
    assert client.get("/api/me/reports", headers={"Authorization": "Bearer " + "a" * 43}).status_code == 401
    assert client.get("/api/me/reports", headers=auth["owner"]).status_code == 200


def test_reporting_without_signing_key_denies_an_authenticated_request(reporting):
    _, auth, engine = reporting
    app = FastAPI()
    app.include_router(create_reports_router(engine, None))
    with TestClient(app) as client:
        response = client.get("/api/me/reports", headers=auth["owner"])
    assert response.status_code == 503
    assert response.json() == {"detail": "Reporting token verification is not configured"}
