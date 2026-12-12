"""Official review decisions for report membership in canonical incidents."""

from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import Connection, text


Version = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]


class IncidentDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["create", "link", "unlink"]
    expected_version: Version
    candidate_id: UUID | None = None
    expected_candidate_version: Version | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Reason contains an invalid character.")
        return value

    @model_validator(mode="after")
    def validate_candidate(self):
        if self.action == "link" and (self.candidate_id is None or self.expected_candidate_version is None):
            raise ValueError("Linking requires a candidate and its version.")
        if self.action != "link" and (self.candidate_id is not None or self.expected_candidate_version is not None):
            raise ValueError("This decision applies to the selected report only.")
        return self


class IncidentEvent(BaseModel):
    request_id: UUID
    report_id: UUID
    candidate_id: UUID | None
    official_id: UUID
    action: Literal["create", "link", "unlink"]
    reason: str
    previous_incident_id: UUID | None
    previous_candidate_incident_id: UUID | None
    incident_id: UUID | None
    occurred_at: AwareDatetime


INCIDENT_HISTORY = text("""
    SELECT request_id, report_id, candidate_id, official_id, action, reason, previous_incident_id,
           previous_candidate_incident_id, incident_id, occurred_at
    FROM incident_link_events
    WHERE report_id = :id OR candidate_id = :id
    ORDER BY occurred_at DESC, request_id DESC LIMIT 30
""")
LOCK_REPORTS = text("""
    SELECT id, city_id, category, incident_id, incident_version, status, verification_status, geom IS NOT NULL AS has_pin
    FROM citizen_reports
    WHERE id = :id OR id = :candidate_id
    ORDER BY id FOR UPDATE
""")
COMPATIBLE_PINS = text("""
    SELECT EXISTS (
        SELECT 1 FROM citizen_reports AS source JOIN citizen_reports AS candidate
            ON source.city_id = candidate.city_id AND source.category = candidate.category
        WHERE source.id = :id AND candidate.id = :candidate_id
            AND source.category <> 'other' AND source.status = 'submitted'
            AND candidate.status = 'submitted' AND source.verification_status <> 'rejected'
            AND candidate.verification_status <> 'rejected'
            AND ST_DWithin(CAST(source.geom AS geography), CAST(candidate.geom AS geography), :radius_m)
    )
""")
ASSIGN_INCIDENT = text("""
    UPDATE citizen_reports SET incident_id = :incident_id, incident_version = incident_version + 1
    WHERE id = :id AND incident_id IS DISTINCT FROM :incident_id
""")


def record_incident_decision(
    connection: Connection, official_id: UUID, report_id: UUID, decision: IncidentDecision,
    request_id: UUID, radius_m: int,
) -> None:
    if decision.candidate_id == report_id:
        raise HTTPException(422, "Choose a different report to link")
    digest = sha256(decision.model_dump_json().encode("utf-8")).hexdigest()
    # Lock a request key even before the first audit row exists, so retries can safely replay.
    connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {
        "key": int.from_bytes(request_id.bytes[:8], "big", signed=True),
    })
    existing = connection.execute(text("""
        SELECT official_id, report_id, request_sha256 FROM incident_link_events
        WHERE request_id = :request_id
    """), {"request_id": request_id}).one_or_none()
    if existing is not None:
        if tuple(existing) != (official_id, report_id, digest):
            raise HTTPException(409, "This decision ID is already used")
        return

    params = {"id": report_id, "candidate_id": decision.candidate_id}
    rows = {row.id: row for row in connection.execute(LOCK_REPORTS, params)}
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
        connection.execute(text("SELECT 1 FROM incidents WHERE id=:id FOR UPDATE"), {"id": source.incident_id})
        if connection.execute(text("SELECT 1 FROM maintenance_tasks WHERE incident_id=:id"), {"id": source.incident_id}).first():
            raise HTTPException(409, "Incident membership is protected once a maintenance task exists")
    else:
        if not connection.execute(COMPATIBLE_PINS, {**params, "radius_m": radius_m}).scalar_one():
            raise HTTPException(409, "Linking requires active reports in the same category within the search radius")
        if source.incident_id is not None and candidate.incident_id is not None:
            if source.incident_id == candidate.incident_id:
                raise HTTPException(409, "These reports already share an incident")
            raise HTTPException(409, "These reports belong to different incidents")
        incident_id = source.incident_id or candidate.incident_id
    if incident_id is None and decision.action != "unlink":
        incident_id = uuid4()
        connection.execute(text("""
            INSERT INTO incidents (id, city_id, category) VALUES (:id, :city_id, :category)
        """), {"id": incident_id, "city_id": source.city_id, "category": source.category})
    if candidate:
        connection.execute(ASSIGN_INCIDENT, {"id": candidate.id, "incident_id": incident_id})

    connection.execute(ASSIGN_INCIDENT, {"id": report_id, "incident_id": incident_id})
    connection.execute(text("""
        INSERT INTO incident_link_events (
            request_id, request_sha256, report_id, candidate_id, official_id, action, reason,
            previous_incident_id, previous_candidate_incident_id, incident_id
        ) VALUES (
            :request_id, :digest, :id, :candidate_id, :official_id, :action, :reason,
            :previous, :previous_candidate, :incident_id
        )
    """), {
        **params, "request_id": request_id, "digest": digest, "official_id": official_id,
        "action": decision.action, "reason": decision.reason, "previous": source.incident_id,
        "previous_candidate": candidate.incident_id if candidate else None, "incident_id": incident_id,
    })
