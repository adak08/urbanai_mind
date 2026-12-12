"""Provisional inspection ranking based on recorded official evidence."""

from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import Connection, bindparam, text

Severity = Literal["low", "moderate", "high"]
FacilityStatus = Literal["unknown", "identified", "none_within_500m"]
EvidenceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$")]


class InspectionReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity
    reason: EvidenceText
    facility_status: FacilityStatus
    facility_name: EvidenceText | None = None
    facility_latitude: Annotated[float, Field(strict=True, ge=-90, le=90)] | None = None
    facility_longitude: Annotated[float, Field(strict=True, ge=-180, le=180)] | None = None
    facility_source: EvidenceText | None = None

    @model_validator(mode="after")
    def check_facility_evidence(self):
        point_fields = (self.facility_name, self.facility_latitude, self.facility_longitude)
        if self.facility_status == "identified":
            if not self.facility_source or any(value is None for value in point_fields):
                raise ValueError("Provide the facility name, coordinates and evidence source.")
        elif any(value is not None for value in point_fields) or (
            (self.facility_status == "unknown") != (self.facility_source is None)
        ):
            raise ValueError("Provide only the coverage source for a reviewed absence.")
        return self


class InspectionPriority(BaseModel):
    incident_id: UUID | None
    report_id: UUID
    category: str
    score: float | None
    first_reported_at: AwareDatetime
    unresolved_days: float
    severity: Severity | None
    reason: str | None
    reviewed_at: AwareDatetime | None
    official_id: UUID | None
    facility_status: FacilityStatus
    facility_name: str | None
    facility_source: str | None
    facility_distance_m: float | None


PRIORITY_SCORES = """
    WITH members AS (
        SELECT report.id AS report_id, report.incident_id, report.category, evidence.severity,
               evidence.reason, evidence.reviewed_at, evidence.official_id,
               COALESCE(evidence.facility_status, 'unknown') AS facility_status,
               evidence.facility_name, evidence.facility_source,
               ST_Distance(CAST(report.geom AS geography), CAST(evidence.facility_geom AS geography))
                   AS facility_distance_m,
               min(report.submitted_at) OVER incident_members AS first_reported_at,
               row_number() OVER (
                   incident_members
                   ORDER BY CASE evidence.severity WHEN 'high' THEN 3 WHEN 'moderate' THEN 2 WHEN 'low' THEN 1 ELSE 0 END DESC,
                            evidence.id DESC NULLS LAST, report.id
               ) AS evidence_rank
        FROM citizen_reports AS report
        LEFT JOIN maintenance_tasks AS maintenance ON maintenance.incident_id = report.incident_id
        LEFT JOIN LATERAL (
            SELECT * FROM inspection_reviews
            WHERE report_id = report.id
            ORDER BY id DESC LIMIT 1
        ) evidence ON TRUE
        WHERE report.city_id = :city_id AND report.geom IS NOT NULL AND report.category <> 'other'
          AND report.status = 'submitted' AND report.verification_status = 'verified'
          AND COALESCE(maintenance.status, 'reopened') <> 'closed'
          AND (CAST(:cell_id AS text) IS NULL OR EXISTS (
              SELECT 1 FROM geo_cells AS scope WHERE scope.city_id = report.city_id
                AND scope.h3_id = :cell_id AND ST_Covers(scope.geom, report.geom)
          ))
        WINDOW incident_members AS (PARTITION BY report.incident_id, CASE WHEN report.incident_id IS NULL THEN report.id END)
    ), factors AS (
        SELECT *, GREATEST(0, EXTRACT(EPOCH FROM (now() - first_reported_at)) / 86400) AS unresolved_days,
               CASE severity WHEN 'low' THEN 1.0 / 3 WHEN 'moderate' THEN 2.0 / 3 WHEN 'high' THEN 1.0 END AS severity_factor,
               CASE facility_status
                   WHEN 'identified' THEN 1.0 - LEAST(1.0, facility_distance_m / 500)
                   WHEN 'none_within_500m' THEN 0.0
               END AS facility_factor
        FROM members WHERE evidence_rank = 1
    )
    SELECT incident_id, report_id, category, first_reported_at, unresolved_days,
           severity, reason, reviewed_at, official_id, facility_status, facility_name,
           facility_source, facility_distance_m,
           CAST(60 * severity_factor AS double precision) AS severity_points,
           CAST(25 * facility_factor AS double precision) AS facility_points,
           CAST(15 * LEAST(unresolved_days / 30, 1) AS double precision) AS duration_points,
           CAST(round(CAST(60 * severity_factor + 25 * facility_factor +
                           15 * LEAST(unresolved_days / 30, 1) AS numeric), 2) AS double precision) AS score
    FROM factors
"""
PRIORITY_QUEUE = text(PRIORITY_SCORES + """
    WHERE CAST(:category AS text) IS NULL OR category=:category
    ORDER BY score DESC NULLS LAST, first_reported_at, report_id
    LIMIT :limit OFFSET :offset
""").bindparams(bindparam("cell_id", value=None), bindparam("category", value=None))


def save_inspection_review(
    connection: Connection, report_id: UUID, official_id: UUID, request_id: UUID, review: InspectionReview,
) -> None:
    digest = sha256(review.model_dump_json().encode("utf-8")).hexdigest()
    connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {
        "key": int.from_bytes(request_id.bytes[:8], "big", signed=True),
    })
    previous = connection.execute(text("""
        SELECT report_id, official_id, request_sha256 FROM inspection_reviews WHERE request_id = :request_id
    """), {"request_id": request_id}).one_or_none()
    if previous is not None:
        if tuple(previous) != (report_id, official_id, digest):
            raise HTTPException(409, "This inspection review ID is already used")
        return

    params = {"report_id": report_id, **review.model_dump()}
    report = connection.execute(text("""
        SELECT category, incident_id, verification_status, status, geom IS NOT NULL AS has_pin
        FROM citizen_reports WHERE id = :report_id FOR UPDATE
    """), params).one_or_none()
    if report is None:
        raise HTTPException(404, "Report not found")
    if (report.status != "submitted" or report.verification_status != "verified"
            or not report.has_pin or report.category in (None, "other")):
        raise HTTPException(409, "Inspection review requires an active verified report with a category and a pin")
    if review.facility_status == "identified" and not connection.execute(text("""
        SELECT ST_DWithin(CAST(geom AS geography),
            CAST(ST_SetSRID(ST_MakePoint(:facility_longitude, :facility_latitude), 4326) AS geography), 500)
        FROM citizen_reports WHERE id = :report_id
    """), params).scalar_one():
        raise HTTPException(422, "The reviewed facility must be within 500 m of the report pin")

    connection.execute(text("""
        INSERT INTO inspection_reviews (
            request_id, request_sha256, report_id, official_id, incident_id, severity, reason,
            facility_status, facility_name, facility_geom, facility_source
        ) VALUES (
            :request_id, :digest, :report_id, :official_id, :incident_id, :severity, :reason,
            :facility_status, :facility_name,
            ST_SetSRID(ST_MakePoint(CAST(:facility_longitude AS float8), CAST(:facility_latitude AS float8)), 4326),
            :facility_source
        )
    """), {**params, "request_id": request_id, "digest": digest, "official_id": official_id, "incident_id": report.incident_id})
