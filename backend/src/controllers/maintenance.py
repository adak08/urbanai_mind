"""Request orchestration for maintenance."""

from typing import Annotated
from uuid import UUID, uuid4
from fastapi import Depends, HTTPException, Response
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.models.accounts import ReportAccount
from backend.src.dependencies.authorization import create_report_authenticator
from backend.src.schemas.maintenance import ApproveTask, CitizenFeedback, FeedbackReview, ScenarioInput, TransitionInput
from backend.src.services.maintenance.tasks import build_draft, transition_task
from backend.src.services.maintenance.scenarios import save_scenario

from backend.src.repositories.maintenance import (
    check_feedback_evidence,
    create_task,
    create_task_event,
    eligible_incident,
    get_scenario,
    get_summary,
    insert_feedback,
    limit_summary_query,
    list_pending_feedback,
    list_tasks,
    lock_feedback,
    lock_feedback_task,
    lock_incident,
    official_assignee,
    owned_report_for_feedback,
    prior_feedback,
    record_feedback_review,
    unresolved_cell_counts,
)

def create_maintenance_handlers(engine: Engine, signing_key: bytes | None) -> dict:
    authenticate = create_report_authenticator(engine, signing_key)

    def official(account: Annotated[ReportAccount, Depends(authenticate)]) -> ReportAccount:
        if account.role != "official":
            raise HTTPException(403, "Official access required.")
        return account

    def maintenance_summary(_account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.begin() as connection:
                limit_summary_query(connection)
                return dict(get_summary(connection).mappings().one())
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance summary is unavailable.") from None

    def scenario(payload: ScenarioInput, account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            return save_scenario(engine, payload, account.id)
        except SQLAlchemyError:
            raise HTTPException(503, "Could not create the scenario.") from None

    def read_scenario(scenario_id: UUID, account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                row = get_scenario(connection, {"id": scenario_id, "actor": account.id}).one_or_none()
        except SQLAlchemyError:
            raise HTTPException(503, "The scenario snapshot is unavailable.") from None
        if row is None:
            raise HTTPException(404, "Scenario snapshot not found.")
        return {"scenario_id": scenario_id, "snapshot_at": row.created_at, **row.snapshot}

    def draft(incident_id: UUID, _account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                return build_draft(connection, incident_id)
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance evidence is unavailable.") from None

    def tasks(_account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                rows = list_tasks(connection).mappings().all()
                cells = unresolved_cell_counts(connection).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance tasks are unavailable.") from None
        return {"tasks": [dict(row) for row in rows], "unresolved_by_cell": [dict(row) for row in cells]}

    def approve(payload: ApproveTask, account: Annotated[ReportAccount, Depends(official)]):
        try:
            with engine.begin() as connection:
                lock_incident(connection, {"id": payload.incident_id})
                incident = eligible_incident(connection, {"cell_id": None, "incident_id": payload.incident_id}).one_or_none()
                if incident is None:
                    raise HTTPException(404, "Eligible incident not found.")
                assignee = official_assignee(connection, {"assignee": payload.assigned_to or account.id}).scalar_one_or_none()
                if assignee is None:
                    raise HTTPException(422, "Choose an authorized official account.")
                task_id = create_task(connection, {"id": uuid4(), "incident": payload.incident_id, "assignee": assignee}).scalar_one_or_none()
                if task_id is None:
                    raise HTTPException(409, "This incident already has an internal maintenance task.")
                create_task_event(connection, {"task": task_id, "actor": account.id, "reason": payload.reason})
        except SQLAlchemyError:
            raise HTTPException(503, "Could not create the internal task.") from None
        return {"task_id": task_id, "status": "assigned", "version": 1}

    def transition(task_id: UUID, payload: TransitionInput, account: Annotated[ReportAccount, Depends(official)]):
        try:
            with engine.begin() as connection:
                version = transition_task(connection, task_id, payload, account.id)
        except SQLAlchemyError:
            raise HTTPException(503, "Could not update the internal task.") from None
        return {"task_id": task_id, "status": payload.status, "version": version}

    def submit_feedback(report_id: UUID, payload: CitizenFeedback, response: Response,
                        account: Annotated[ReportAccount, Depends(authenticate)]):
        response.headers["Cache-Control"] = "no-store"
        if account.role != "citizen":
            raise HTTPException(403, "Citizen reporting access required.")
        params = {"report": report_id, "actor": account.id, **payload.model_dump()}
        try:
            with engine.begin() as connection:
                report = owned_report_for_feedback(connection, params).one_or_none()
                if report is None:
                    raise HTTPException(404, "Report not found.")
                task = lock_feedback_task(connection, {"incident": report.incident_id}).one_or_none() if report.incident_id else None
                if task is None or report.status != "submitted" or report.verification_status != "verified":
                    raise HTTPException(409, "Feedback requires a verified report with a closed maintenance task.")
                params["task"] = task.id
                previous = prior_feedback(connection, params).one_or_none()
                if previous:
                    if (previous.outcome, previous.note) != (payload.outcome, payload.note):
                        raise HTTPException(409, "Feedback has already been submitted for this closure.")
                    return {"feedback_id": previous.id}
                if task.status != "closed" or task.version != payload.closure_version:
                    raise HTTPException(409, "The maintenance status changed. Refresh your report before sending feedback.")
                feedback_id = insert_feedback(connection, {**params, "id": uuid4()}).scalar_one()
        except SQLAlchemyError:
            raise HTTPException(503, "Could not save maintenance feedback.") from None
        return {"feedback_id": feedback_id}

    def feedback_queue(_account: Annotated[ReportAccount, Depends(official)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                records = list_pending_feedback(connection).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Maintenance feedback is unavailable.") from None
        return {"feedback": [dict(record) for record in records]}

    def review_feedback(feedback_id: UUID, payload: FeedbackReview,
                        account: Annotated[ReportAccount, Depends(official)]):
        try:
            with engine.begin() as connection:
                feedback = lock_feedback(connection, {"id": feedback_id}).one_or_none()
                if feedback is None:
                    raise HTTPException(404, "Feedback not found.")
                if feedback.decision:
                    raise HTTPException(409, "This feedback has already been reviewed.")
                if payload.decision == "reopened":
                    matches = check_feedback_evidence(connection, {"report": feedback.report_id, "task": feedback.task_id}).scalar_one_or_none()
                    if feedback.outcome != "still_present" or matches is None:
                        raise HTTPException(409, "This feedback cannot support reopening the linked task.")
                    transition_task(connection, feedback.task_id, TransitionInput(
                        expected_version=feedback.closure_version, status="reopened", reason=payload.note,
                        evidence=payload.evidence,
                    ), account.id)
                record_feedback_review(connection, {"id": feedback_id, "decision": payload.decision, "actor": account.id, "note": payload.note})
        except SQLAlchemyError:
            raise HTTPException(503, "Could not review maintenance feedback.") from None
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return {
        "maintenance_summary": maintenance_summary,
        "scenario": scenario,
        "read_scenario": read_scenario,
        "draft": draft,
        "tasks": tasks,
        "approve": approve,
        "transition": transition,
        "submit_feedback": submit_feedback,
        "feedback_queue": feedback_queue,
        "review_feedback": review_feedback,
    }
