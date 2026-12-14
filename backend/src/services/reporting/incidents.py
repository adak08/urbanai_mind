"""Official review decisions for report membership in canonical incidents."""

from hashlib import sha256
from uuid import UUID, uuid4
from fastapi import HTTPException
from sqlalchemy import Connection

from backend.src.schemas.incidents import IncidentDecision

from backend.src.repositories.incidents import (
    assign_incident,
    compatible_pins,
    incident_has_task,
    incident_replay,
    insert_incident,
    lock_canonical_incident,
    lock_incident_request,
    lock_reports,
    record_incident_event,
)

def record_incident_decision(
    connection: Connection, official_id: UUID, report_id: UUID, decision: IncidentDecision,
    request_id: UUID, radius_m: int,
) -> None:
    if decision.candidate_id == report_id:
        raise HTTPException(422, "Choose a different report to link")
    digest = sha256(decision.model_dump_json().encode("utf-8")).hexdigest()
    # Lock a request key even before the first audit row exists, so retries can safely replay.
    lock_incident_request(connection, {
        "key": int.from_bytes(request_id.bytes[:8], "big", signed=True),
    })
    existing = incident_replay(connection, {"request_id": request_id}).one_or_none()
    if existing is not None:
        if tuple(existing) != (official_id, report_id, digest):
            raise HTTPException(409, "This decision ID is already used")
        return

    params = {"id": report_id, "candidate_id": decision.candidate_id}
    rows = {row.id: row for row in lock_reports(connection, params)}
    source = rows.get(report_id)
    candidate = rows.get(decision.candidate_id)
    if source is None or (decision.action == "link" and candidate is None):
        raise HTTPException(404, "Report not found")
    if source.incident_version != decision.expected_version or (
        candidate is not None and candidate.incident_version != decision.expected_candidate_version
    ):
        raise HTTPException(409, "A report's incident membership changed. Reload the comparison.")

    incident_id = None
    if decision.action == "create":
        if (source.incident_id is not None or source.status != "submitted" or source.verification_status != "verified"
                or not source.has_pin or not source.category or source.category == "other"):
            raise HTTPException(409, "Choose a verified, categorized report with a confirmed pin and no existing incident")
    elif candidate is None:
        if source.incident_id is None:
            raise HTTPException(409, "Report has no incident to unlink")
        lock_canonical_incident(connection, {"id": source.incident_id})
        if incident_has_task(connection, {"id": source.incident_id}).first():
            raise HTTPException(409, "Incident membership is protected once a maintenance task exists")
    else:
        if not compatible_pins(connection, {**params, "radius_m": radius_m}).scalar_one():
            raise HTTPException(409, "Linking requires active reports in the same category within the search radius")
        if source.incident_id is not None and candidate.incident_id is not None:
            if source.incident_id == candidate.incident_id:
                raise HTTPException(409, "These reports already share an incident")
            raise HTTPException(409, "These reports belong to different incidents")
        incident_id = source.incident_id or candidate.incident_id
    if incident_id is None and decision.action != "unlink":
        incident_id = uuid4()
        insert_incident(connection, {"id": incident_id, "city_id": source.city_id, "category": source.category})
    if candidate:
        assign_incident(connection, {"id": candidate.id, "incident_id": incident_id})

    assign_incident(connection, {"id": report_id, "incident_id": incident_id})
    record_incident_event(connection, {
        **params, "request_id": request_id, "digest": digest, "official_id": official_id,
        "action": decision.action, "reason": decision.reason, "previous": source.incident_id,
        "previous_candidate": candidate.incident_id if candidate else None, "incident_id": incident_id,
    })
