"""Incident search acceptance cases using labeled records in a disposable schema."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text

from backend.src.agents.planning import incident_query_filters
from backend.src.schemas.inspection_priority import InspectionReview
from backend.src.services.reporting.inspection_priority import save_inspection_review
from backend.tests.test_reports import reporting


def test_chandigarh_calendar_boundaries():
    now = datetime(2026, 3, 1, 19, 0, tzinfo=UTC)
    filters, error = incident_query_filters("show verified incidents yesterday", now)
    assert error is None
    assert filters.submitted_from == datetime(2026, 2, 28, 18, 30, tzinfo=UTC)
    assert filters.submitted_before == datetime(2026, 3, 1, 18, 30, tzinfo=UTC)
    filters, error = incident_query_filters("show incidents in the past 2 weeks", now)
    assert not error and filters.submitted_from == now - timedelta(weeks=2)


def test_official_incident_search_and_hotspot_map(reporting):
    client, auth, engine = reporting
    now = datetime.now(UTC)
    with engine.begin() as connection:
        cells = connection.execute(text("""
            SELECT h3_id FROM geo_cells WHERE resolution=9 AND NOT is_partial ORDER BY h3_id
        """)).scalars().all()
        first, second = cells[0], cells[-1]
        user = connection.execute(text("SELECT id FROM report_accounts WHERE role='citizen' LIMIT 1")).scalar_one()
        canonical = uuid4()
        connection.execute(text("INSERT INTO incidents (id,city_id,category) VALUES (:id,'IN-CH','pothole')"),
                           {"id": canonical})
        for cell, review, incident, age in [
            (first, "verified", canonical, 1), (first, "verified", canonical, 1),
            (first, "verified", None, 1), (first, "rejected", None, 1),
            (second, "verified", None, 1), (second, "verified", None, 20),
        ]:
            connection.execute(text("""
                INSERT INTO citizen_reports (id,user_id,city_id,description,category,submitted_at,geom,h3_id,
                    location_source,verification_status,incident_id,idempotency_key,request_sha256)
                SELECT :id,:user,'IN-CH','TEST incident scope','pothole',:at,ST_PointOnSurface(geom),h3_id,
                    'manual_pin',:review,:incident,:id,repeat('a',64) FROM geo_cells WHERE h3_id=:cell
            """), {"id": uuid4(), "user": user, "at": now-timedelta(days=age), "review": review,
                   "incident": incident, "cell": cell})

        representative = connection.execute(text("SELECT id FROM citizen_reports WHERE incident_id=:id LIMIT 1"),
                                            {"id": canonical}).scalar_one()
        reviewer = connection.execute(text("SELECT id FROM report_accounts WHERE role='official' LIMIT 1")).scalar_one()
        save_inspection_review(connection, representative, reviewer, uuid4(), InspectionReview(
            severity="high", reason="TEST field inspection", facility_status="none_within_500m",
            facility_source="TEST reviewed inventory"))

    def ask(message, context=None, role="official"):
        response = client.post("/api/copilot/query", headers=auth[role],
                               json={"message": message, "context": context or {}})
        assert response.status_code == 200, response.text
        return response.json()

    assert "1 rejected submissions" in ask("Count rejected potholes")["answer"]
    comparison = ask("Count rejected potholes; count verified potholes in the last 7 days")
    assert [tool["name"] for tool in comparison["tools"]] == ["search_incidents", "search_incidents"]
    assert "1 rejected submissions" in comparison["answer"]
    assert "4 verified submissions in 3 distinct groups" in comparison["answer"]
    scoped = ask("Show potholes with minimum inspection priority 50 in the last 7 days")
    assert "2 verified submissions in 1 distinct groups" in scoped["answer"]
    assert "severity high" in scoped["answer"]
    assert "severity 60.00/60" in scoped["answer"] and "facility proximity 0.00/25" in scoped["answer"]
    assert "score N/A" not in scoped["answer"]
    assert "no eligible" in ask("Show garbage inspection priority in the last 7 days")["answer"]
    assert "0 verified submissions" in ask("Count closed potholes")["answer"]
    assert "4 verified submissions in 3 distinct groups" in ask("Count unresolved potholes in the past 7 days")["answer"]
    radius = ask("Show potholes within 0.1 km of the selected cell", {"selected_cell_id": first})
    assert "3 verified submissions in 2 distinct groups" in radius["answer"] and "Within 100 m" in radius["answer"]
    query = "Show pothole hotspots on the map in the last 7 days"
    ranked = ask(query, {"selected_cell_id": second, "remember": True})
    assert ranked["map_actions"] == [
        {"type": "select_cell", "resolution": 9, "cell_ids": [first]},
        {"type": "highlight_features", "resolution": 9, "cell_ids": [first, second]},
        {"type": "fit_bounds", "resolution": 9, "cell_ids": [first, second]},
    ]
    assert "Reporting coverage varies" in ranked["answer"]
    assert "Highest available inspection priority" in ranked["answer"]
    with engine.connect() as connection:
        audit = connection.execute(text("SELECT actor_id,outcome,tools FROM investigation_audit WHERE id=:id"),
                                   {"id": ranked["investigation_id"]}).one()
        assert audit.actor_id and audit.outcome == "answered" and audit.tools[0]["name"] == "search_incidents"
    history = client.get(f"/api/copilot/conversations/{ranked['conversation_id']}", headers=auth["official"]).json()
    assert history["turns"][0]["answer"] is None and first not in str(history["turns"])
    assert "3 verified submissions in 2 distinct groups" in ranked["answer"]
    local = ask("Show pothole hotspots in this cell and its neighbouring cells", {"selected_cell_id": first})
    assert first in local["answer"] and second not in local["answer"]
    assert "Reporting coverage varies" in local["answer"]
    denied = ask(query, role="owner")
    assert not denied["map_actions"] and first not in denied["answer"]
    for invalid in ("Count verified and rejected potholes", "Count potholes last year",
                    "Show potholes within 4 km", "Show potholes within 500 m of Delhi"):
        answer = ask(invalid, {"selected_cell_id": first})
        assert all(item["name"] != "search_incidents" for item in answer["tools"]), invalid
    assert not ask("Show garbage hotspots on the map")["map_actions"]
