from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import text

from backend.src.services.monitoring import checks as monitoring_worker
from backend.src.schemas.copilot import CopilotContext, CopilotQuery
from backend.src.agents.workflow import build_copilot_workflow
from backend.src.services.monitoring.warnings import anomaly_score
from backend.src.schemas.inspection_priority import InspectionReview
from backend.src.services.reporting.inspection_priority import save_inspection_review
from backend.src.services.monitoring.checks import monitor_once, monitor_report_activity, process_report_events, run_monitoring_checks
from backend.tests.test_reports import reporting, submit


def test_human_approved_maintenance_changes_operational_counts_only(reporting):
    client, auth, engine = reporting
    report = submit(client, auth["owner"], {
        "description": "TEST MAINTENANCE FIXTURE", "category": "waterlogging",
        "location": {"latitude": 30.74, "longitude": 76.77, "confirmed": True},
    })
    assert report.status_code == 201, report.text
    known = report.json()
    incident = uuid4()
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO incidents (id, city_id, category) VALUES (:id,'IN-CH','waterlogging')"),
                           {"id": incident})
        connection.execute(text("""
            UPDATE citizen_reports SET verification_status='verified', incident_id=:incident WHERE id=:report
        """), {"incident": incident, "report": known["id"]})
    root = "/api/maintenance"
    official = auth["official"]
    assert client.get(f"{root}/summary", headers=auth["owner"]).status_code == 403
    summary = client.get(f"{root}/summary", headers=official)
    assert summary.status_code == 200, summary.text
    assert summary.headers["Cache-Control"] == "no-store"
    assert summary.json()["backlog"] == [{"category": "waterlogging", "unresolved_incidents": 1,
                                          "awaiting_resolution_review": 0}]
    assert client.get(f"{root}/incidents/{incident}/draft", headers=auth["owner"]).status_code == 403
    draft = client.get(f"{root}/incidents/{incident}/draft", headers=official)
    assert draft.status_code == 200, draft.text
    assert draft.json()["kind"] == "draft"
    assert client.get(f"{root}/tasks", headers=official).json()["tasks"] == []
    scenario = client.post(f"{root}/scenarios", headers=official, json={"incident_ids": [str(incident)]})
    assert scenario.status_code == 201, scenario.text
    assert scenario.json()["baseline_count"] == 1 and scenario.json()["remaining_count"] == 0
    snapshot_url = f"{root}/scenarios/{scenario.json()['scenario_id']}"
    assert client.get(snapshot_url, headers=official).json() == scenario.json()
    assert client.get(snapshot_url, headers=auth["owner"]).status_code == 403
    with engine.begin() as connection:
        reviewer = connection.execute(text("SELECT id FROM report_accounts WHERE role='official'")).scalar_one()
        save_inspection_review(connection, known["id"], reviewer, uuid4(), InspectionReview(
            severity="high", reason="TEST evidence", facility_status="none_within_500m", facility_source="TEST coverage",
        ))
    sim = client.post("/api/copilot/query", headers=official, json={
        "message": "What if we repair the top one eligible incident?",
    }).json()
    assert sim["status"] == "answered" and not sim["map_actions"]
    assert sim["scenario"]["kind"] == "hypothetical" and sim["scenario"]["selected_incident_ids"] == [str(incident)]
    assert client.get(f"{root}/scenarios/{sim['scenario']['scenario_id']}", headers=official).status_code == 200
    assert client.get(f"{root}/tasks", headers=official).json()["unresolved_by_cell"][0]["unresolved_incidents"] == 1
    assert client.post(f"{root}/scenarios", headers=official, json={"incident_ids": [str(incident)] * 2}).status_code == 422
    payload = {"incident_id": str(incident), "reason": "TEST approved inspection"}
    assert client.post(f"{root}/tasks", headers=official, json=payload).status_code == 422
    approved = client.post(f"{root}/tasks", headers=official, json={**payload, "human_approved": True})
    assert approved.status_code == 201, approved.text
    task_id = approved.json()["task_id"]
    url = f"{root}/tasks/{task_id}"
    feedback_url = f"{root}/reports/{known['id']}/feedback"
    feedback = {"closure_version": 4, "outcome": "still_present", "note": "TEST issue still present"}
    assert client.post(feedback_url, headers=auth["owner"], json=feedback).status_code == 409

    def transition(version, status, evidence=None, credentials=None):
        return client.patch(url, headers=credentials or official, json={
            "expected_version": version, "status": status, "reason": "TEST field review", "evidence": evidence,
        })

    assert transition(1, "in_progress", credentials=auth["owner"]).status_code == 403
    assert transition(1, "closed", "TEST notes").status_code == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: transition(1, "in_progress").status_code, range(2)))
    assert sorted(results) == [200, 409]
    assert transition(1, "resolution_pending", "TEST work observed").status_code == 409
    assert transition(2, "resolution_pending", "TEST work observed").status_code == 200
    assert client.get(f"{root}/summary", headers=official).json()["backlog"][0]["awaiting_resolution_review"] == 1
    assert transition(3, "closed").status_code == 422
    alert_id = uuid4()
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO early_warnings(id,investigation_id,city_id,cell_id,incident_category,category,
                occurred_at,expires_at,status,evidence)
            SELECT :id,:run,city_id,h3_id,category,'verified_report_anomaly',now(),now()+interval '1 day',
                'active',jsonb_build_object('value',1) FROM citizen_reports WHERE id=:report
        """), {"id": alert_id, "run": uuid4(), "report": known["id"]})
    detail = f"/api/cities/IN-CH/early-warnings/{alert_id}"
    assert client.get(detail, headers=official).json()["current_unresolved_groups"] == 1
    assert transition(3, "closed", "TEST official confirmation").status_code == 200
    closed_summary = client.get(f"{root}/summary", headers=official).json()
    assert closed_summary["backlog"] == [] and closed_summary["recent_closures"] == 1
    assert client.get(detail, headers=official).json()["current_unresolved_groups"] == 0
    closed = client.post("/api/copilot/query", headers=official, json={"message": "Count closed waterlogging incidents"})
    assert "1 verified submissions in 1 distinct groups" in closed.json()["answer"]
    assert client.get(f"{root}/tasks", headers=official).json()["unresolved_by_cell"] == []
    tracked, = client.get("/api/me/reports", headers=auth["owner"]).json()
    assert tracked["maintenance"]["status"] == "closed" and tracked["maintenance"]["feedback"] is None
    assert client.post(feedback_url, headers=auth["other"], json=feedback).status_code == 404
    assert client.post(feedback_url, headers=official, json=feedback).status_code == 403
    assert client.post(feedback_url, headers=auth["owner"], json={**feedback, "closure_version": 3}).status_code == 409
    submitted = client.post(feedback_url, headers=auth["owner"], json=feedback)
    assert submitted.status_code == 200, submitted.text
    assert client.post(feedback_url, headers=auth["owner"], json=feedback).json() == submitted.json()
    assert client.post(feedback_url, headers=auth["owner"], json={**feedback, "outcome": "resolved"}).status_code == 409
    assert client.get(f"{root}/feedback", headers=auth["owner"]).status_code == 403
    [queued] = client.get(f"{root}/feedback", headers=official).json()["feedback"]
    assert queued["id"] == submitted.json()["feedback_id"] and queued["can_reopen"]
    assert "submitted_by" not in queued
    assert client.get(f"{root}/tasks", headers=official).json()["unresolved_by_cell"] == []
    review_url = f"{root}/feedback/{queued['id']}"
    review = {"decision": "reopened", "note": "TEST compared to original report"}
    assert client.patch(review_url, headers=auth["owner"], json=review).status_code == 403
    assert client.patch(review_url, headers=official, json=review).status_code == 422
    assert client.patch(review_url, headers=official, json={**review, "evidence": "TEST defect recurred"}).status_code == 204
    reopened_summary = client.get(f"{root}/summary", headers=official).json()
    assert reopened_summary["recent_reopenings"] == 1 and reopened_summary["backlog"][0]["unresolved_incidents"] == 1
    assert client.patch(review_url, headers=official, json={**review, "evidence": "TEST defect recurred"}).status_code == 409
    assert client.get(f"{root}/feedback", headers=official).json()["feedback"] == []
    tracking = client.get(f"/api/reports/{known['id']}", headers=auth["owner"]).json()["maintenance"]
    assert tracking["status"] == "reopened" and tracking["feedback"]["decision"] == "reopened"
    report_answer = client.post("/api/copilot/query", headers=auth["owner"], json={
        "message": "Show report status", "context": {"report_id": known["id"]},
    }).json()
    assert "Maintenance: reopened" in report_answer["answer"]
    assert "Citizen feedback: reopened" in report_answer["answer"]
    assert client.get(detail, headers=official).json()["current_unresolved_groups"] == 1
    with engine.begin() as connection:
        connection.execute(text("UPDATE early_warnings SET status='expired' WHERE id=:id"), {"id": alert_id})
    assert client.get(f"{root}/tasks", headers=official).json()["unresolved_by_cell"][0]["unresolved_incidents"] == 1
    with engine.connect() as connection:
        history = connection.execute(text("""
            SELECT next_status FROM maintenance_events WHERE task_id=:id ORDER BY version
        """), {"id": task_id}).scalars().all()
    assert history == ["assigned", "in_progress", "resolution_pending", "closed", "reopened"]
    [task] = [task for task in client.get(f"{root}/tasks", headers=official).json()["tasks"] if task["id"] == task_id]
    assert [event["next_status"] for event in task["recent_events"]] == history
    assert transition(5, "in_progress").status_code == 200
    assert transition(6, "resolution_pending", "TEST new field observation").status_code == 200
    assert transition(7, "closed", "TEST reviewed new field observation").status_code == 200
    next_feedback = client.post(feedback_url, headers=auth["owner"], json={**feedback, "closure_version": 8, "outcome": "resolved"})
    assert next_feedback.status_code == 200, next_feedback.text
    next_review = f"{root}/feedback/{next_feedback.json()['feedback_id']}"
    assert client.patch(next_review, headers=official, json={**review, "evidence": "TEST evidence"}).status_code == 409
    assert client.patch(next_review, headers=official, json={"decision": "reviewed", "note": "TEST resolution confirmed"}).status_code == 204
    assert client.get(f"/api/reports/{known['id']}", headers=auth["owner"]).json()["maintenance"]["feedback"]["decision"] == "reviewed"
    with engine.begin() as connection:
        connection.execute(text("""
            UPDATE maintenance_events SET occurred_at=now()-INTERVAL '31 days' WHERE task_id=:id AND version=4
        """), {"id": task_id})
    activity = client.get(f"{root}/summary", headers=official).json()
    assert activity["recent_closures"] == 1 and activity["previous_closures"] == 1


def test_anomaly_investigation_cooldown_and_recovery_are_isolated(reporting, monkeypatch):
    _, _, engine = reporting
    assert anomaly_score(50, [10] * 11) is None
    assert anomaly_score(50, [10] * 12) is None
    current = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO monitoring_pm25 (station_id, sensor_id, observed_at, retrieved_at, value)
            VALUES (991, 9991, :observed, :observed, :value)
        """), [{"observed": current - timedelta(days=day), "value": 10 + day % 3} for day in range(1, 13)])

    def sample(at, value, status="recent"):
        return {
            "city_id": "IN-CH", "source": "TEST isolated station", "unit": "µg/m³",
            "stations": [{
                "location_id": 991, "sensor_id": 9991, "name": "TEST station", "source_url": "https://example.test/test",
                "valid_at": at, "retrieved_at": at, "status": status, "concentration_ug_m3": value,
            }],
        }

    period_sample = sample(current, 40)
    period_sample["stations"][0]["averaging_period_minutes"] = 15
    period_sample["stations"][0]["location_id"] = 992
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO monitoring_pm25 (station_id,sensor_id,observed_at,retrieved_at,value)
            SELECT 992,sensor_id,observed_at,retrieved_at,value FROM monitoring_pm25 WHERE station_id=991
        """))
    screened = monitor_once(engine, lambda _: period_sample, lambda _: None)
    assert screened["stored"] == 1 and screened["comparable"] == 0 and screened["published"] == 0

    with monkeypatch.context() as patch:
        def unavailable(*args, **kwargs):
            raise RuntimeError("TEST isolated investigation outage")

        patch.setattr(monitoring_worker, "build_copilot_workflow", lambda *args, **kwargs: SimpleNamespace(
            invoke=unavailable))
        pending = monitor_once(engine, lambda _: sample(current, 40), lambda _: None)
        assert pending["stored"] == 1 and pending["published"] == 0 and pending["failed"] == 1
    def forecast(_city):
        return {"source": "TEST CAMS fixture", "source_url": "https://example.test/forecast", "unit": "µg/m³",
                "concentration_ug_m3": 31, "retrieved_at": current, "target_at": current + timedelta(hours=6)}

    retried = monitor_once(engine, lambda _: sample(current, 40), lambda _: None, forecast)
    assert retried["stored"] == 0 and retried["published"] == 1
    for at, reading, status in (
        (current, 40, "recent"), (current, 40, "recent"),
        (current + timedelta(minutes=10), 50, "stale"),
        (current + timedelta(minutes=20), 40, "recent"), (current + timedelta(minutes=30), 11, "recent"),
    ):
        monitor_once(engine, lambda _: sample(at, reading, status), lambda _: None)
    with engine.connect() as connection:
        alert = connection.execute(text("SELECT id, status, evidence FROM early_warnings WHERE station_id=991")).one()
        assert alert.status == "recovered"
        assert alert.evidence["comparable_days"] == 12
        [prediction] = alert.evidence["forecast_context"]
        assert prediction["kind"] == "predicted" and prediction["forecast"]["concentration_ug_m3"] == 31
        assert connection.execute(text("SELECT count(*) FROM monitoring_pm25 WHERE station_id=991")).scalar_one() == 15
    newer_at = current + timedelta(minutes=30)
    readers = [sample(newer_at, 11), sample(newer_at, 11, "stale")]
    for reading in readers:
        reading["stations"].insert(0, {**reading["stations"][0], "location_id": 998, "status": "recent"})
        graph = build_copilot_workflow(engine, pm25=lambda _: reading)
        result = graph.invoke({"investigation_id": uuid4(), "account": None, "request": CopilotQuery(
            message="Investigate this warning", context=CopilotContext(alert_id=alert.id),
        )})["response"]
        assert result.status == "answered" and "Suggested review" in result.answer
        measured = [item for section in result.sections for item in section.city_evidence if item.kind == "measured"]
        if reading["stations"][1]["status"] == "recent":
            assert "Later reading at the same station" in result.answer
            assert [item.valid_at for item in measured] == [current, newer_at]
        else:
            assert "later fresh reading" in result.answer
            assert [item.valid_at for item in measured] == [current]


def test_facility_distance_and_map_actions_use_the_validated_grid(reporting):
    client, auth, engine = reporting
    with engine.begin() as connection:
        cell = connection.execute(text("SELECT h3_id FROM geo_cells WHERE NOT is_partial ORDER BY h3_id LIMIT 1")).scalar_one()
        connection.execute(text("""
            INSERT INTO facility_snapshots VALUES (:digest, 'IN-CH', 'https://www.openstreetmap.org/copyright', now(), now())
        """), {"digest": "a" * 64})
        connection.execute(text("""
            INSERT INTO critical_facilities SELECT :digest, 'node', 1, 'hospital', 'TEST fixture hospital',
                ST_PointOnSurface(geom)::geography FROM geo_cells WHERE city_id='IN-CH' AND h3_id=:cell
        """), {"digest": "a" * 64, "cell": cell})
    uri = "/api/copilot/query"
    facilities = client.post(uri, json={"message": "Find hospitals within 500 metres of this selected cell",
                                       "context": {"selected_cell_id": cell}})
    assert facilities.status_code == 200, facilities.text
    assert "TEST fixture hospital · hospital · 0 m" in facilities.json()["answer"]
    assert facilities.json()["map_actions"][0]["cell_ids"] == [cell]
    combined = client.post(uri, headers=auth["official"], json={
        "message": "Show inspection priority and nearby hospitals in this selected cell",
        "context": {"selected_cell_id": cell},
    }).json()
    assert {item["name"] for item in combined["tools"]} == {"get_cell_data", "get_inspection_priority", "find_nearby_facilities"}
    assert "TEST fixture hospital" in combined["answer"]
    fit = client.post(uri, json={"message": "Zoom to this cell", "context": {"selected_cell_id": cell}}).json()
    assert fit["map_actions"][-1]["type"] == "fit_bounds"
    clear = client.post(uri, json={"message": "Clear highlights"}).json()
    assert clear["map_actions"] == [{"type": "clear_highlights"}]
    layer = client.post(uri, json={"message": "Show historical sidewalk labels"}).json()
    assert layer["map_actions"] == [{"type": "set_layer", "layer": "sidewalk_sample"}]
    filtered = client.post(uri, json={"message": "Show partial cells"}).json()
    assert filtered["map_actions"] == [{"type": "set_filter", "filter": "partial"}]


def test_report_activity_alert_is_official_only(reporting, monkeypatch):
    client, auth, engine = reporting
    observed = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    with engine.begin() as connection:
        user = connection.execute(text("SELECT id FROM report_accounts WHERE role='citizen' LIMIT 1")).scalar_one()
        official = connection.execute(text("SELECT id FROM report_accounts WHERE role='official' LIMIT 1")).scalar_one()
        cell = connection.execute(text("SELECT h3_id FROM geo_cells WHERE NOT is_partial ORDER BY h3_id LIMIT 1")).scalar_one()
        rows = [
            {"id": uuid4(), "user": user, "official": official, "cell": cell, "at": observed - timedelta(days=day)}
            for day in range(13) for _ in range(12 if day == 0 else 1 + day % 3)
        ]
        connection.execute(text("""
            INSERT INTO citizen_reports (id, user_id, city_id, description, category, submitted_at, geom, h3_id,
                location_source, verification_status, idempotency_key, request_sha256)
            SELECT :id, :user, 'IN-CH', 'TEST verified activity fixture', 'garbage',
                :at, ST_PointOnSurface(geom), h3_id, 'manual_pin', 'verified', :id, repeat('a',64)
            FROM geo_cells WHERE h3_id=:cell AND city_id='IN-CH'
        """), rows)
        connection.execute(text("""
            INSERT INTO report_reviews (report_id, official_id, previous_status, decision, reason, reviewed_at)
            VALUES (:id, :official, 'unverified', 'verified', 'TEST review', :at)
        """), rows)
    # Fail after publication to exercise atomic rollback of the warning and its event receipts.
    screen = monitoring_worker.screen_report_scopes

    def fail_after_publication(*args):
        result = screen(*args)
        if result["published"]:
            raise RuntimeError("TEST interrupted delivery")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(monitoring_worker, "screen_report_scopes", fail_after_publication)
        assert process_report_events(engine)["failed"] == 12
    with engine.connect() as connection:
        assert connection.execute(text("""
            SELECT count(*) FROM report_reviews WHERE monitor_attempted_at IS NOT NULL
                AND monitor_processed_at IS NULL
        """)).scalar_one() == 12
        assert connection.execute(text("SELECT count(*) FROM early_warnings WHERE cell_id=:cell"),
                                  {"cell": cell}).scalar_one() == 0
    assert process_report_events(engine) == {"processed": 12, "failed": 0, "stale": 0, "published": 1}
    assert process_report_events(engine)["processed"] == 0
    with engine.connect() as connection:
        linked = connection.execute(text("""
            SELECT monitor_warning_id, count(*) FROM report_reviews
            WHERE monitor_warning_id IS NOT NULL GROUP BY monitor_warning_id
        """)).one()
        assert linked[1] == 12
    monitor_report_activity(engine)
    monitor_report_activity(engine)
    route = "/api/cities/IN-CH/early-warnings"
    active = client.get(route, headers=auth["official"])
    assert active.status_code == 200, active.text
    record, = [item for item in active.json()["alerts"] if item["category"] == "verified_report_anomaly"]
    assert str(linked[0]) == record["id"]
    assert record["evidence"]["value"] == 12 and record["evidence"]["comparable_days"] == 12
    assert record["evidence"]["inspection_context"] == {"scored_groups": 0, "peak_priority": None}
    assert isinstance(record["evidence"]["facility_context"], list)
    assert client.get(f"{route}/{record['id']}").status_code == 404
    query = {"message": "Investigate this warning", "context": {
        "alert_id": record["id"], "selected_cell_id": "890000000000000",
        "incident_filters": {"review": "unverified"},
    }}
    public = client.post("/api/copilot/query", json=query).json()
    assert public["status"] == "insufficient_evidence" and not public["map_actions"]
    investigation = client.post("/api/copilot/query", json=query, headers=auth["official"]).json()
    assert investigation["status"] == "answered"
    assert investigation["map_actions"][0]["cell_ids"] == [cell]
    assert [item["name"] for item in investigation["tools"]] == [
        "get_neighbouring_cells", "get_early_warning", "search_incidents",
    ]
    assert "verified submissions" in investigation["answer"] and "unresolved" in investigation["answer"]
    queue = "/api/cities/IN-CH/official-alert-review"
    assert client.get(queue).status_code == 401
    assert client.get(queue, headers=auth["owner"]).status_code == 403
    acknowledge = f"{route}/{record['id']}/acknowledge"
    assert client.post(acknowledge, json={"reason": "TEST evidence read"}, headers=auth["official"]).status_code == 204
    assert client.post(acknowledge, json={"reason": "TEST duplicate"}, headers=auth["official"]).status_code == 409
    [reviewed] = client.get(queue, headers=auth["official"]).json()["alerts"]
    assert reviewed["effective_status"] == "active" and reviewed["reviews"][0]["action"] == "acknowledged"
    review = f"{route}/{record['id']}/retract"
    assert client.post(review, json={"reason": "TEST reviewed source correction"}, headers=auth["owner"]).status_code == 403
    assert client.post(review, json={"reason": "TEST reviewed source correction"}, headers=auth["official"]).status_code == 204
    assert client.get(f"{route}/{record['id']}", headers=auth["official"]).json()["status"] == "retracted"
    assert client.get(queue, headers=auth["official"]).json()["alerts"] == []
    [historical] = [item for item in client.get(f"{queue}?view=history", headers=auth["official"]).json()["alerts"]
                    if item["id"] == record["id"]]
    assert [review["action"] for review in historical["reviews"]] == ["acknowledged", "retracted"]
    assert "retracted" in client.post("/api/copilot/query", json=query, headers=auth["official"]).json()["answer"]
    # Replay a delivered event after official retraction, as during recovery from an old checkpoint.
    with engine.begin() as connection:
        connection.execute(text("""
            UPDATE report_reviews SET monitor_processed_at=NULL, monitor_warning_id=NULL WHERE report_id=:id
        """), {"id": rows[0]["id"]})
    assert process_report_events(engine) == {"processed": 1, "failed": 0, "stale": 0, "published": 0}
    with engine.connect() as connection:
        receipt = connection.execute(text("""
            SELECT w.id, w.status FROM report_reviews r JOIN early_warnings w ON w.id=r.monitor_warning_id
            WHERE r.report_id=:id
        """), {"id": rows[0]["id"]}).one()
        assert str(receipt.id) == record["id"] and receipt.status == "retracted"


def test_monitoring_failure_does_not_skip_other_checks(reporting):
    client, auth, engine = reporting
    alert_id = uuid4()
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO early_warnings (id, investigation_id, city_id, station_id, category, occurred_at,
                                        expires_at, status, evidence)
            VALUES (:id, :run, 'IN-CH', 991, 'station_pm25_anomaly', now() - interval '2 hours',
                    now() - interval '1 hour', 'active', '{}')
        """), {"id": alert_id, "run": uuid4()})

    def failed_reader(_city):
        raise RuntimeError("TEST isolated reader failure")

    assert run_monitoring_checks(engine, failed_reader, lambda _: None) == ["station_pm25"]
    queue = client.get("/api/cities/IN-CH/official-alert-review?view=history", headers=auth["official"]).json()
    [alert] = [item for item in queue["alerts"] if item["id"] == str(alert_id)]
    assert alert["status"] == "expired"
    checks = {item["name"]: item for item in queue["checks"]}
    assert checks["station_pm25"]["status"] == "failed"
    assert checks["alert_expiry"]["counts"] == {"expired": 1}
    assert checks["verified_reports"]["status"] == "ok"
    assert run_monitoring_checks(engine, lambda _: {"stations": []}, lambda _: None) == []
    refreshed = client.get("/api/cities/IN-CH/official-alert-review", headers=auth["official"]).json()["checks"]
    assert {item["name"] for item in refreshed} == {
        "alert_expiry", "station_pm25", "verified_reports", "report_events", "city_source_refresh",
    }
    assert all(item["status"] == "ok" for item in refreshed)
