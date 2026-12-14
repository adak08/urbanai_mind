"""Provisional inspection ranking based on recorded official evidence."""

from hashlib import sha256
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import Connection

from backend.src.schemas.inspection_priority import InspectionReview

from backend.src.repositories.inspection_priority import (
    close_enough_for_review,
    inspection_replay,
    lock_inspection_report,
    lock_priority_request,
    record_inspection_review,
)

def save_inspection_review(
    connection: Connection, report_id: UUID, official_id: UUID, request_id: UUID, review: InspectionReview,
) -> None:
    digest = sha256(review.model_dump_json().encode("utf-8")).hexdigest()
    lock_priority_request(connection, {
        "key": int.from_bytes(request_id.bytes[:8], "big", signed=True),
    })
    previous = inspection_replay(connection, {"request_id": request_id}).one_or_none()
    if previous is not None:
        if tuple(previous) != (report_id, official_id, digest):
            raise HTTPException(409, "This inspection review ID is already used")
        return

    params = {"report_id": report_id, **review.model_dump()}
    report = lock_inspection_report(connection, params).one_or_none()
    if report is None:
        raise HTTPException(404, "Report not found")
    if (report.status != "submitted" or report.verification_status != "verified"
            or not report.has_pin or report.category in (None, "other")):
        raise HTTPException(409, "Inspection review requires an active verified report with a category and a pin")
    if review.facility_status == "identified" and not close_enough_for_review(connection, params).scalar_one():
        raise HTTPException(422, "The reviewed facility must be within 500 m of the report pin")

    record_inspection_review(connection, {**params, "request_id": request_id, "digest": digest, "official_id": official_id, "incident_id": report.incident_id})
