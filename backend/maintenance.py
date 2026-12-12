"""Official-only what-if snapshots and approved internal maintenance workflow."""

import json
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.inspection_priority import PRIORITY_QUEUE
from backend.report_access import ReportAccount, create_report_authenticator


MaintenanceStatus = Literal["assigned", "in_progress", "resolution_pending", "closed", "reopened"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$")]
Cell = Annotated[str, StringConstraints(pattern=r"^8[89][0-9a-f]{13}$")]


class ScenarioInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_ids: Annotated[list[UUID], Field(max_length=25)] = Field(default_factory=list)
    top_k: Annotated[int, Field(ge=1, le=25)] | None = None
    cell_id: Cell | None = None

    @model_validator(mode="after")
    def validate_selection(self):
        if bool(self.incident_ids) == (self.top_k is not None):
            raise ValueError("Choose incident IDs or a priority count.")
        if len(self.incident_ids) != len(set(self.incident_ids)):
            raise ValueError("Incident IDs must be distinct.")
        return self


class ScenarioSummary(BaseModel):
    scenario_id: UUID
    snapshot_at: AwareDatetime
    kind: Literal["hypothetical"]
    selected_incident_ids: list[UUID]
    baseline_count: int
    selected_count: int
    remaining_count: int
    reduction_percent: float | None
    affected_cells: list[Cell]
    assumption: str
    coverage: str


class ApproveTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: UUID
    assigned_to: UUID | None = None
    reason: Note
    human_approved: Literal[True]


class TransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[int, Field(ge=1)]
    status: MaintenanceStatus
    reason: Note
    evidence: Note | None = None


class CitizenFeedback(BaseModel, extra="forbid"):
    closure_version: Annotated[int, Field(ge=1)]
    outcome: Literal["resolved", "still_present"]
    note: Note


class FeedbackReview(BaseModel, extra="forbid"):
    decision: Literal["reviewed", "reopened"]
    note: Note
    evidence: Note | None = None


ELIGIBLE = text("""
    SELECT incident.id, incident.category, array_agg(DISTINCT report.h3_id)
        FILTER (WHERE report.h3_id IS NOT NULL) AS cells
    FROM incidents AS incident
    JOIN citizen_reports AS report ON report.incident_id = incident.id
    LEFT JOIN maintenance_tasks AS task ON task.incident_id = incident.id
    WHERE incident.city_id = 'IN-CH' AND report.city_id = incident.city_id
      AND report.status = 'submitted' AND report.verification_status = 'verified'
      AND COALESCE(task.status, 'reopened') <> 'closed'
      AND (CAST(:incident_id AS uuid) IS NULL OR incident.id = :incident_id)
      AND (CAST(:cell_id AS text) IS NULL OR EXISTS(
          SELECT 1 FROM geo_cells AS cell WHERE cell.city_id = incident.city_id AND cell.h3_id = :cell_id
            AND ST_Covers(cell.geom, report.geom)
      ))
    GROUP BY incident.id, incident.category ORDER BY incident.id
    LIMIT 10001
""")
ALLOWED = {"assigned": {"in_progress"}, "in_progress": {"resolution_pending"},
           "resolution_pending": {"closed", "in_progress"}, "closed": {"reopened"}, "reopened": {"in_progress"}}
LOCK_TASK = text("SELECT status, version FROM maintenance_tasks WHERE id=:id FOR UPDATE")
MAINTENANCE_SUMMARY = text("""
    WITH boundaries AS (
        SELECT statement_timestamp() AS snapshot_at,
               statement_timestamp() - INTERVAL '720 hours' AS recent_start,
               statement_timestamp() - INTERVAL '1440 hours' AS previous_start
    ), backlog AS (
        SELECT incident.category, count(*) AS unresolved_incidents,
               count(*) FILTER (WHERE task.status = 'resolution_pending') AS awaiting_resolution_review
        FROM incidents AS incident
        LEFT JOIN maintenance_tasks AS task ON task.incident_id = incident.id
        WHERE incident.city_id = 'IN-CH' AND task.status IS DISTINCT FROM 'closed'
          AND EXISTS (
              SELECT 1 FROM citizen_reports AS report
              WHERE report.incident_id = incident.id AND report.city_id = incident.city_id
                AND report.status = 'submitted' AND report.verification_status = 'verified'
          )
        GROUP BY incident.category
    ), activity AS (
        SELECT count(*) FILTER (WHERE event.next_status='closed' AND event.occurred_at >= boundaries.recent_start) AS recent_closures,
               count(*) FILTER (WHERE event.next_status='closed' AND event.occurred_at < boundaries.recent_start) AS previous_closures,
               count(*) FILTER (WHERE event.next_status='reopened' AND event.occurred_at >= boundaries.recent_start) AS recent_reopenings,
               count(*) FILTER (WHERE event.next_status='reopened' AND event.occurred_at < boundaries.recent_start) AS previous_reopenings
        FROM maintenance_events AS event
        JOIN maintenance_tasks AS task ON task.id = event.task_id
        JOIN incidents AS incident ON incident.id = task.incident_id
        CROSS JOIN boundaries
        WHERE incident.city_id='IN-CH' AND event.next_status IN ('closed','reopened')
          AND event.occurred_at >= boundaries.previous_start AND event.occurred_at < boundaries.snapshot_at
    )
    SELECT boundaries.*, activity.*,
           COALESCE((SELECT jsonb_agg(to_jsonb(backlog) ORDER BY unresolved_incidents DESC, category) FROM backlog), '[]'::jsonb) AS backlog
    FROM boundaries CROSS JOIN activity
""")


def transition_task(connection, task_id, payload, actor):
    task = connection.execute(LOCK_TASK, {"id": task_id}).one_or_none()
    if task is None:
        raise HTTPException(404, "Task not found.")
    if task.version != payload.expected_version or payload.status not in ALLOWED[task.status]:
        raise HTTPException(409, "Invalid transition or outdated task version.")
    if payload.status in ("resolution_pending", "closed", "reopened") and not payload.evidence:
        raise HTTPException(422, "Provide reviewed evidence or field notes.")
    version = task.version + 1
    params = {"id": task_id, "version": version, "actor": actor, "previous": task.status,
              "status": payload.status, "reason": payload.reason, "evidence": payload.evidence}
    connection.execute(text("""
        UPDATE maintenance_tasks SET status=:status, version=:version, updated_at=now() WHERE id=:id
    """), params)
    connection.execute(text("""
        INSERT INTO maintenance_events (task_id, version, actor_id, previous_status, next_status, reason, evidence)
        VALUES (:id, :version, :actor, :previous, :status, :reason, :evidence)
    """), params)
    return version


def build_draft(connection, incident_id: UUID) -> dict:
    incident = connection.execute(ELIGIBLE, {"cell_id": None, "incident_id": incident_id}).one_or_none()
    if incident is None:
        raise HTTPException(404, "Eligible incident not found.")
    ranked = connection.execute(PRIORITY_QUEUE, {"city_id": "IN-CH", "limit": 10_000, "offset": 0}).all()
    priority = next((item.score for item in ranked if item.incident_id == incident_id), None)
    return {
        "kind": "draft", "incident_id": incident_id, "category": incident.category, "cells": incident.cells or [],
        "priority": priority, "suggested_action": "Review the original verified evidence and inspect the reported condition.",
        "limitation": "Internal draft requires official approval before task creation.",
    }


def scenario_result(connection, payload: ScenarioInput) -> dict:
    if payload.cell_id and connection.execute(text("""
        SELECT h3_id FROM geo_cells WHERE city_id = 'IN-CH' AND h3_id = :cell
    """), {"cell": payload.cell_id}).scalar_one_or_none() is None:
        raise HTTPException(404, "The selected pilot cell is unavailable.")
    rows = connection.execute(ELIGIBLE, {"cell_id": payload.cell_id, "incident_id": None}).all()
    if len(rows) > 10_000:
        raise HTTPException(422, "Narrow the scenario to a pilot cell.")
    baseline = {row.id: row for row in rows}
    selected = payload.incident_ids
    if payload.top_k is not None:
        ranked = connection.execute(PRIORITY_QUEUE, {"city_id": "IN-CH", "limit": 10_000, "offset": 0}).all()
        selected = [item.incident_id for item in ranked if item.incident_id in baseline and item.score is not None][:payload.top_k]
        if len(selected) < payload.top_k:
            raise HTTPException(422, "There are too few eligible incidents with a reviewed score.")
    if any(incident not in baseline for incident in selected):
        raise HTTPException(422, "Each selection must be a verified unresolved canonical incident in scope.")
    total, repaired = len(baseline), len(selected)
    return {
        "kind": "hypothetical", "baseline_incident_ids": [str(item) for item in baseline],
        "selected_incident_ids": [str(item) for item in selected], "baseline_count": total,
        "selected_count": repaired, "remaining_count": total - repaired,
        "reduction_percent": round(100 * repaired / total, 2) if total else None,
        "affected_cells": sorted({cell for item in selected for cell in baseline[item].cells or []}),
        "assumption": "Each selected incident is repaired successfully.",
        "coverage": "Verified unresolved canonical incidents with linked submissions in UrbanMind.",
    }


def save_scenario(engine: Engine, payload: ScenarioInput, actor: UUID) -> dict:
    scenario_id = uuid4()
    with engine.begin() as connection:
        connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
        result = scenario_result(connection, payload)
        timestamp = connection.execute(text("""
            INSERT INTO maintenance_scenarios (id, official_id, snapshot)
            VALUES (:id, :actor, CAST(:snapshot AS jsonb)) RETURNING created_at
        """), {"id": scenario_id, "actor": actor, "snapshot": json.dumps(result)}).scalar_one()
    return {"scenario_id": scenario_id, "snapshot_at": timestamp, **result}


def create_maintenance_router(engine: Engine, signing_key: bytes | None) -> APIRouter:
    router = APIRouter(prefix="/api/maintenance")
    authenticate = create_report_authenticator(engine, signing_key)

    def official(account: Annotated[ReportAccount, Depends(authenticate)]) -> ReportAccount:
        if account.role != "official":
            raise HTTPException(403, "Official access required.")
        return account

    @router.get("/summary")
    def maintenance_summary(_account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.begin() as connection:
                connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
                return dict(connection.execute(MAINTENANCE_SUMMARY).mappings().one())
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance summary is unavailable.") from None

    @router.post("/scenarios", status_code=201)
    def scenario(payload: ScenarioInput, account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            return save_scenario(engine, payload, account.id)
        except SQLAlchemyError:
            raise HTTPException(503, "Could not create the scenario.") from None

    @router.get("/scenarios/{scenario_id}")
    def read_scenario(scenario_id: UUID, account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                row = connection.execute(text("""
                    SELECT created_at, snapshot FROM maintenance_scenarios WHERE id=:id AND official_id=:actor
                """), {"id": scenario_id, "actor": account.id}).one_or_none()
        except SQLAlchemyError:
            raise HTTPException(503, "The scenario snapshot is unavailable.") from None
        if row is None:
            raise HTTPException(404, "Scenario snapshot not found.")
        return {"scenario_id": scenario_id, "snapshot_at": row.created_at, **row.snapshot}

    @router.get("/incidents/{incident_id}/draft")
    def draft(incident_id: UUID, _account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                return build_draft(connection, incident_id)
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance evidence is unavailable.") from None

    @router.get("/tasks")
    def tasks(_account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                rows = connection.execute(text("""
                    SELECT task.id, task.incident_id, task.assigned_to, task.status, task.version, task.updated_at,
                           coalesce(history.events, '[]'::jsonb) AS recent_events
                    FROM maintenance_tasks task
                    LEFT JOIN LATERAL (
                        SELECT jsonb_agg(to_jsonb(event) ORDER BY event.version) AS events FROM (
                            SELECT version, next_status, occurred_at, reason FROM maintenance_events
                            WHERE task_id=task.id ORDER BY version DESC LIMIT 12
                        ) event
                    ) history ON true
                    ORDER BY task.updated_at DESC, task.id LIMIT 50
                """)).mappings().all()
                cells = connection.execute(text("""
                    SELECT report.h3_id, count(DISTINCT incident.id) AS unresolved_incidents
                    FROM incidents AS incident JOIN citizen_reports AS report ON report.incident_id=incident.id
                    LEFT JOIN maintenance_tasks AS task ON task.incident_id=incident.id
                    WHERE incident.city_id='IN-CH' AND report.status='submitted'
                      AND report.verification_status='verified' AND report.h3_id IS NOT NULL
                      AND COALESCE(task.status, 'reopened') <> 'closed'
                    GROUP BY report.h3_id ORDER BY report.h3_id
                """)).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance tasks are unavailable.") from None
        return {"tasks": [dict(row) for row in rows], "unresolved_by_cell": [dict(row) for row in cells]}

    @router.post("/tasks", status_code=201)
    def approve(payload: ApproveTask, account: Annotated[ReportAccount, Depends(official)]):
        try:
            with engine.begin() as connection:
                connection.execute(text("SELECT 1 FROM incidents WHERE id=:id FOR UPDATE"), {"id": payload.incident_id})
                incident = connection.execute(ELIGIBLE, {"cell_id": None, "incident_id": payload.incident_id}).one_or_none()
                if incident is None:
                    raise HTTPException(404, "Eligible incident not found.")
                assignee = connection.execute(text("""
                    SELECT id FROM report_accounts WHERE id=:assignee AND role='official'
                """), {"assignee": payload.assigned_to or account.id}).scalar_one_or_none()
                if assignee is None:
                    raise HTTPException(422, "Choose an authorized official account.")
                task_id = connection.execute(text("""
                    INSERT INTO maintenance_tasks (id, incident_id, assigned_to, status)
                    VALUES (:id, :incident, :assignee, 'assigned')
                    ON CONFLICT (incident_id) DO NOTHING RETURNING id
                """), {"id": uuid4(), "incident": payload.incident_id, "assignee": assignee}).scalar_one_or_none()
                if task_id is None:
                    raise HTTPException(409, "This incident already has an internal maintenance task.")
                connection.execute(text("""
                    INSERT INTO maintenance_events (task_id, version, actor_id, next_status, reason)
                    VALUES (:task, 1, :actor, 'assigned', :reason)
                """), {"task": task_id, "actor": account.id, "reason": payload.reason})
        except SQLAlchemyError:
            raise HTTPException(503, "Could not create the internal task.") from None
        return {"task_id": task_id, "status": "assigned", "version": 1}

    @router.patch("/tasks/{task_id}")
    def transition(task_id: UUID, payload: TransitionInput, account: Annotated[ReportAccount, Depends(official)]):
        try:
            with engine.begin() as connection:
                version = transition_task(connection, task_id, payload, account.id)
        except SQLAlchemyError:
            raise HTTPException(503, "Could not update the internal task.") from None
        return {"task_id": task_id, "status": payload.status, "version": version}

    @router.post("/reports/{report_id}/feedback")
    def submit_feedback(report_id: UUID, payload: CitizenFeedback, response: Response,
                        account: Annotated[ReportAccount, Depends(authenticate)]):
        response.headers["Cache-Control"] = "no-store"
        if account.role != "citizen":
            raise HTTPException(403, "Citizen reporting access required.")
        params = {"report": report_id, "actor": account.id, **payload.model_dump()}
        try:
            with engine.begin() as connection:
                report = connection.execute(text("""
                    SELECT incident_id, status, verification_status FROM citizen_reports
                    WHERE id=:report AND user_id=:actor AND city_id='IN-CH' FOR UPDATE
                """), params).one_or_none()
                if report is None:
                    raise HTTPException(404, "Report not found.")
                task = connection.execute(text("""
                    SELECT id, status, version FROM maintenance_tasks WHERE incident_id=:incident FOR UPDATE
                """), {"incident": report.incident_id}).one_or_none() if report.incident_id else None
                if task is None or report.status != "submitted" or report.verification_status != "verified":
                    raise HTTPException(409, "Feedback requires a verified report with a closed maintenance task.")
                params["task"] = task.id
                previous = connection.execute(text("""
                    SELECT id, outcome, note FROM maintenance_feedback
                    WHERE report_id=:report AND task_id=:task AND closure_version=:closure_version
                """), params).one_or_none()
                if previous:
                    if (previous.outcome, previous.note) != (payload.outcome, payload.note):
                        raise HTTPException(409, "Feedback has already been submitted for this closure.")
                    return {"feedback_id": previous.id}
                if task.status != "closed" or task.version != payload.closure_version:
                    raise HTTPException(409, "The maintenance status changed. Refresh your report before sending feedback.")
                feedback_id = connection.execute(text("""
                    INSERT INTO maintenance_feedback (id, report_id, task_id, closure_version, submitted_by, outcome, note)
                    VALUES (:id, :report, :task, :closure_version, :actor, :outcome, :note) RETURNING id
                """), {**params, "id": uuid4()}).scalar_one()
        except SQLAlchemyError:
            raise HTTPException(503, "Could not save maintenance feedback.") from None
        return {"feedback_id": feedback_id}

    @router.get("/feedback")
    def feedback_queue(_account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                records = connection.execute(text("""
                    SELECT feedback.id, feedback.report_id, feedback.task_id, feedback.outcome, feedback.note,
                           feedback.submitted_at, report.category, report.h3_id,
                           (feedback.outcome = 'still_present' AND task.status = 'closed'
                            AND task.version = feedback.closure_version AND report.incident_id IS NOT DISTINCT FROM task.incident_id
                            AND report.status = 'submitted' AND report.verification_status = 'verified') AS can_reopen
                    FROM maintenance_feedback AS feedback
                    JOIN maintenance_tasks AS task ON task.id = feedback.task_id
                    JOIN citizen_reports AS report ON report.id = feedback.report_id
                    WHERE feedback.decision IS NULL ORDER BY feedback.submitted_at, feedback.id LIMIT 50
                """)).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance feedback is unavailable.") from None
        return {"feedback": [dict(record) for record in records]}

    @router.patch("/feedback/{feedback_id}", status_code=204)
    def review_feedback(feedback_id: UUID, payload: FeedbackReview,
                        account: Annotated[ReportAccount, Depends(official)]):
        try:
            with engine.begin() as connection:
                feedback = connection.execute(text("""
                    SELECT task_id, report_id, closure_version, outcome, decision
                    FROM maintenance_feedback WHERE id=:id FOR UPDATE
                """), {"id": feedback_id}).one_or_none()
                if feedback is None:
                    raise HTTPException(404, "Feedback not found.")
                if feedback.decision:
                    raise HTTPException(409, "This feedback has already been reviewed.")
                if payload.decision == "reopened":
                    matches = connection.execute(text("""
                        SELECT report.id FROM citizen_reports AS report JOIN maintenance_tasks AS task
                            ON task.incident_id = report.incident_id
                        WHERE report.id=:report AND task.id=:task AND report.status='submitted'
                            AND report.verification_status='verified' FOR UPDATE OF report
                    """), {"report": feedback.report_id, "task": feedback.task_id}).scalar_one_or_none()
                    if feedback.outcome != "still_present" or matches is None:
                        raise HTTPException(409, "This feedback cannot support reopening the linked task.")
                    transition_task(connection, feedback.task_id, TransitionInput(
                        expected_version=feedback.closure_version, status="reopened", reason=payload.note,
                        evidence=payload.evidence,
                    ), account.id)
                connection.execute(text("""
                    UPDATE maintenance_feedback SET decision=:decision, reviewer_id=:actor,
                        review_note=:note, reviewed_at=now() WHERE id=:id
                """), {"id": feedback_id, "decision": payload.decision, "actor": account.id, "note": payload.note})
        except SQLAlchemyError:
            raise HTTPException(503, "Could not review maintenance feedback.") from None
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
