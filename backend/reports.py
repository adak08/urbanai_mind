from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, ValidationError, field_validator, model_validator
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from backend.cloudinary_photos import CloudinaryPhotos
from backend.incidents import INCIDENT_HISTORY, IncidentDecision, IncidentEvent, record_incident_decision
from backend.inspection_priority import PRIORITY_QUEUE, PRIORITY_SCORES, InspectionPriority, InspectionReview, save_inspection_review
from backend.report_access import ReportAccount, create_report_authenticator
from backend.report_embeddings import ReportEmbedder
from backend.report_photos import MAX_PHOTO_BYTES, MAX_REQUEST_BYTES, normalize_photo
from backend.report_similarity import concept_similarity, infrastructure_concepts


Category = Literal[
    "pothole", "damaged_footpath", "missing_curb_ramp", "pedestrian_obstacle",
    "garbage", "waterlogging", "broken_streetlight", "other",
]
LOCATION_FIELD = """
    CASE WHEN geom IS NOT NULL THEN jsonb_build_object(
        'latitude', ST_Y(geom), 'longitude', ST_X(geom), 'source', location_source
    ) END AS location
"""
REPORT_FIELDS = f"""
    id, city_id, description, category, submitted_at, observed_at, h3_id,
    status, verification_status, privacy_status, location_accuracy_m, {LOCATION_FIELD},
    EXISTS (SELECT 1 FROM report_photos WHERE report_id = citizen_reports.id) AS has_photo,
    (SELECT reason FROM report_reviews WHERE report_id = citizen_reports.id ORDER BY id DESC LIMIT 1) AS review_reason
"""
MAINTENANCE_TRACKING = """
    (SELECT jsonb_build_object('status', task.status, 'version', task.version,
        'updated_at', task.updated_at, 'feedback', (
            SELECT jsonb_build_object('closure_version', feedback.closure_version, 'outcome', feedback.outcome,
                                      'decision', feedback.decision, 'submitted_at', feedback.submitted_at)
            FROM maintenance_feedback AS feedback
            WHERE feedback.report_id = citizen_reports.id AND feedback.task_id = task.id
            ORDER BY feedback.closure_version DESC LIMIT 1
        )) FROM maintenance_tasks AS task WHERE task.incident_id = citizen_reports.incident_id
          AND citizen_reports.status = 'submitted' AND citizen_reports.verification_status = 'verified'
    ) AS maintenance
"""
GET_REPORT = text(f"""
    SELECT {REPORT_FIELDS}, {MAINTENANCE_TRACKING} FROM citizen_reports
    WHERE id = :id AND (:official OR user_id = :account_id)
""")
LIST_REPORTS = text(f"""
    SELECT {REPORT_FIELDS}, {MAINTENANCE_TRACKING} FROM citizen_reports
    WHERE :official OR user_id = :account_id
    ORDER BY submitted_at DESC, id DESC LIMIT :limit OFFSET :offset
""")
NEARBY_RADIUS_M = 20
NEARBY_LIMIT = 10
GET_INCIDENT_REPORT = text(f"""
    SELECT {REPORT_FIELDS}, incident_id, incident_version FROM citizen_reports WHERE id = :id
""")
NEARBY_REPORTS = text(f"""
    SELECT {REPORT_FIELDS}, incident_id, incident_version, matches.distance_m
    FROM citizen_reports
    JOIN (
        SELECT nearby.id AS candidate_id,
               ST_Distance(CAST(nearby.geom AS geography), CAST(source.geom AS geography)) AS distance_m
        FROM citizen_reports AS source
        JOIN citizen_reports AS nearby ON nearby.city_id = source.city_id
            AND nearby.category = source.category AND nearby.id <> source.id
        WHERE source.id = :id AND source.geom IS NOT NULL
            AND source.status = 'submitted' AND source.verification_status <> 'rejected'
            AND nearby.geom IS NOT NULL AND nearby.category <> 'other'
            AND nearby.status = 'submitted' AND nearby.verification_status <> 'rejected'
            AND ST_DWithin(CAST(nearby.geom AS geography), CAST(source.geom AS geography), :radius_m)
        ORDER BY distance_m, nearby.id
        LIMIT :limit
    ) AS matches ON matches.candidate_id = citizen_reports.id
    ORDER BY matches.distance_m, citizen_reports.id
""")
REPORT_CELL_COUNTS = text(f"""
    WITH priorities AS ({PRIORITY_SCORES}), detail_cells AS (
        SELECT h3_id FROM geo_cells WHERE city_id = :city_id AND resolution = 9
    ), per_cell AS (
        SELECT report.h3_id, cell.h3_id AS mapped_h3_id, count(*) AS total,
               count(*) FILTER (WHERE verification_status = 'unverified') AS unverified,
               count(*) FILTER (WHERE verification_status = 'needs_information') AS needs_information,
               count(*) FILTER (WHERE verification_status = 'verified') AS verified,
               count(*) FILTER (WHERE verification_status = 'rejected') AS rejected,
               max(p.score) FILTER (WHERE report.verification_status='verified' AND report.status='submitted') AS peak_priority
        FROM citizen_reports AS report LEFT JOIN detail_cells AS cell ON cell.h3_id = report.h3_id
        LEFT JOIN priorities p ON COALESCE(p.incident_id,p.report_id)=COALESCE(report.incident_id,report.id)
        WHERE report.city_id = :city_id
        GROUP BY report.h3_id, cell.h3_id
    )
    SELECT jsonb_build_object(
        'city_id', CAST(:city_id AS text),
        'resolution', 9,
        'mapped_reports', coalesce(sum(total) FILTER (WHERE mapped_h3_id IS NOT NULL), 0),
        'reports_without_pins', coalesce(sum(total) FILTER (WHERE h3_id IS NULL), 0),
        'reports_outside_current_grid', coalesce(sum(total) FILTER (WHERE h3_id IS NOT NULL AND mapped_h3_id IS NULL), 0),
        'cells', coalesce(jsonb_agg(jsonb_build_object(
            'h3_id', mapped_h3_id, 'total', total, 'unverified', unverified,
            'needs_information', needs_information, 'verified', verified, 'rejected', rejected, 'peak_priority', peak_priority
        ) ORDER BY mapped_h3_id) FILTER (WHERE mapped_h3_id IS NOT NULL), '[]'::jsonb)
    )
    FROM per_cell
    HAVING EXISTS (SELECT 1 FROM detail_cells)
""")
FIND_REPLAY = text(f"""
    SELECT request_sha256, {REPORT_FIELDS} FROM citizen_reports
    WHERE user_id = :account_id AND idempotency_key = :idempotency_key
""")
LOCATE_REPORT = text("""
    WITH point AS (
        SELECT ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326) AS geom
    )
    SELECT ST_Covers(boundary.geom, point.geom) AS covered, cell.h3_id
    FROM geo_boundaries AS boundary CROSS JOIN point
    LEFT JOIN LATERAL (
        SELECT h3_id FROM geo_cells
        WHERE city_id = boundary.city_id AND resolution = 9 AND ST_Covers(geom, point.geom)
        ORDER BY h3_id LIMIT 1
    ) AS cell ON true
    WHERE boundary.city_id = 'IN-CH'
""")
INSERT_REPORT = text(f"""
    INSERT INTO citizen_reports (
        id, user_id, city_id, description, category, observed_at, geom, h3_id,
        location_source, location_accuracy_m, idempotency_key, request_sha256
    )
    VALUES (
        :id, :account_id, 'IN-CH', :description, :category, :observed_at,
        ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326), :h3_id,
        :location_source, :location_accuracy_m, :idempotency_key, :request_sha256
    )
    RETURNING {REPORT_FIELDS}
""")


class ConfirmedPin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    latitude: Annotated[float, Field(ge=-90, le=90)]
    longitude: Annotated[float, Field(ge=-180, le=180)]
    confirmed: Literal[True]
    source: Literal["manual_pin", "gps"] = "manual_pin"
    accuracy_m: Annotated[FiniteFloat, Field(ge=0)] | None = None

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_explicit_confirmation(cls, value: object) -> Literal[True]:
        if value is not True:
            raise ValueError("Confirm the incident pin explicitly.")
        return True

    @model_validator(mode="after")
    def check_source(self):
        if (self.source == "gps") != (self.accuracy_m is not None):
            raise ValueError("GPS pins require device accuracy. Manual pins omit it.")
        return self


class NewReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    category: Category | None = None
    observed_at: AwareDatetime | None = None
    location: ConfirmedPin | None = None

    @field_validator("description")
    @classmethod
    def reject_null_bytes(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Description contains an invalid character.")
        return value

    @field_validator("observed_at")
    @classmethod
    def normalize_observation_time(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            value = value.astimezone(UTC)
            if value > datetime.now(UTC):
                raise ValueError("Observation time cannot be in the future.")
        return value


class ReportLocation(BaseModel):
    latitude: float
    longitude: float
    source: Literal["manual_pin", "gps"]


class FeedbackStatus(BaseModel):
    closure_version: int
    outcome: Literal["resolved", "still_present"]
    decision: Literal["reviewed", "reopened"] | None
    submitted_at: AwareDatetime


class ReportMaintenance(BaseModel):
    status: Literal["assigned", "in_progress", "resolution_pending", "closed", "reopened"]
    version: int
    updated_at: AwareDatetime
    feedback: FeedbackStatus | None


class Report(BaseModel):
    id: UUID
    city_id: Literal["IN-CH"]
    description: str
    category: Category | None
    submitted_at: AwareDatetime
    observed_at: AwareDatetime | None
    h3_id: str | None
    status: str
    verification_status: str
    privacy_status: str
    location_accuracy_m: float | None
    location: ReportLocation | None
    has_photo: bool
    review_reason: str | None
    maintenance: ReportMaintenance | None = None


class IncidentReport(Report):
    incident_id: UUID | None
    incident_version: int


class TextSimilarity(BaseModel):
    method: Literal["infrastructure_concepts_v1"]
    score: Annotated[float, Field(ge=0, le=1)] | None
    shared_concepts: list[str]


class EmbeddingSimilarity(BaseModel):
    model_version: str
    cosine: Annotated[float, Field(ge=-1, le=1)]


class NearbyReport(IncidentReport):
    distance_m: float
    similarity: TextSimilarity
    embedding: EmbeddingSimilarity | None = None


class NearbyReportPage(BaseModel):
    report: IncidentReport
    eligibility: Literal["eligible", "missing_pin", "missing_category", "inactive"]
    radius_m: int
    candidates: list[NearbyReport]
    recent_incident_events: list[IncidentEvent]


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_status: Literal["unverified", "needs_information"]
    decision: Literal["needs_information", "verified", "rejected"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Reason contains an invalid character.")
        return value


def create_reports_router(
    engine: Engine,
    signing_key: bytes | None,
    *,
    photo_storage: Literal["postgres", "cloudinary"] = "postgres",
    cloudinary_photos: CloudinaryPhotos | None = None,
    report_embedder: ReportEmbedder | None = None,
) -> APIRouter:
    if photo_storage not in ("postgres", "cloudinary"):
        raise ValueError("REPORT_PHOTO_STORAGE must be postgres or cloudinary.")
    authenticate = create_report_authenticator(engine, signing_key)

    def prevent_caching(response: Response):
        response.headers["Cache-Control"] = "no-store"

    router = APIRouter(dependencies=[Depends(prevent_caching)])

    def store_report(
        payload: NewReport,
        response: Response,
        account: ReportAccount,
        idempotency_key: UUID,
        photo: tuple[bytes, str] | None = None,
    ):
        if account.role != "citizen":
            raise HTTPException(status_code=403, detail="Citizen reporting access required")

        pin = payload.location
        # Preserve the serialized request hash for existing manual-pin retries.
        excluded = {"location": {"source", "accuracy_m"}} if pin and pin.source == "manual_pin" else None
        request_content = payload.model_dump_json(exclude=excluded)
        if photo:
            request_content += "\n" + photo[1]
        digest = sha256(request_content.encode("utf-8")).hexdigest()
        params = {"account_id": account.id, "idempotency_key": idempotency_key}
        coordinates = {"latitude": pin.latitude if pin else None, "longitude": pin.longitude if pin else None}
        try:
            with engine.begin() as connection:
                # Serialize this account's submissions so retries and rate checks see committed rows.
                connection.execute(text("""
                    SELECT id FROM report_accounts WHERE id = :account_id FOR UPDATE
                """), {"account_id": account.id}).scalar_one()
                existing = connection.execute(FIND_REPLAY, params).mappings().one_or_none()
                if existing:
                    if existing["request_sha256"] != digest:
                        raise HTTPException(status_code=409, detail="Idempotency key is already used by a different report")
                    response.status_code = 200
                    return existing

                count = connection.execute(text("""
                    SELECT count(*) FROM citizen_reports
                    WHERE user_id = :account_id AND submitted_at >= now() - interval '10 minutes'
                """), {"account_id": account.id}).scalar_one()
                if count >= 10:
                    raise HTTPException(status_code=429, detail="Report submission rate limit reached", headers={"Retry-After": "600"})

                h3_id = None
                if pin:
                    location = connection.execute(LOCATE_REPORT, coordinates).one_or_none()
                    if location is None:
                        raise HTTPException(status_code=503, detail="Chandigarh pilot boundary unavailable")
                    if not location.covered:
                        raise HTTPException(status_code=422, detail="Pin must be inside the approximate Chandigarh pilot boundary")
                    if not location.h3_id:
                        raise HTTPException(status_code=503, detail="Chandigarh detail grid unavailable at this pin")
                    h3_id = location.h3_id

                report = connection.execute(INSERT_REPORT, {
                    **params, **coordinates, "id": uuid4(), "description": payload.description,
                    "category": payload.category, "observed_at": payload.observed_at, "h3_id": h3_id,
                    "location_source": pin.source if pin else None,
                    "location_accuracy_m": pin.accuracy_m if pin else None, "request_sha256": digest,
                }).mappings().one()
                if photo:
                    content, photo_digest = photo
                    cloud_name = None
                    public_id = None
                    if photo_storage == "cloudinary":
                        if cloudinary_photos is None:
                            raise HTTPException(status_code=503, detail="Private photo storage is not configured")
                        public_id = cloudinary_photos.store(account.id, idempotency_key, digest, content)
                        cloud_name = cloudinary_photos.cloud_name
                    connection.execute(text("""
                        INSERT INTO report_photos (report_id, content, sha256, cloudinary_cloud_name, cloudinary_public_id)
                        VALUES (:report_id, :content, :sha256, :cloud_name, :public_id)
                    """), {
                        "report_id": report["id"], "content": None if public_id else content,
                        "sha256": photo_digest, "cloud_name": cloud_name, "public_id": public_id,
                    })
                    return {**report, "has_photo": True}
                return report
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Report could not be stored") from None

    @router.post("/api/reports", response_model=Report, status_code=201, responses={200: {"model": Report}})
    def submit(
        payload: NewReport,
        response: Response,
        account: Annotated[ReportAccount, Depends(authenticate)],
        idempotency_key: Annotated[UUID, Header()],
    ):
        return store_report(payload, response, account, idempotency_key)

    @router.post("/api/reports/with-photo", response_model=Report, status_code=201, responses={200: {"model": Report}})
    async def submit_with_photo(
        request: Request,
        response: Response,
        account: Annotated[ReportAccount, Depends(authenticate)],
        idempotency_key: Annotated[UUID, Header()],
    ):
        if account.role != "citizen":
            raise HTTPException(status_code=403, detail="Citizen reporting access required")
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
            raise HTTPException(status_code=415, detail="Use multipart form data for a report with a photo.")
        size = request.headers.get("content-length", "")
        if not size.isascii() or not size.isdecimal():
            raise HTTPException(status_code=411, detail="A content length is required for photo submissions.")
        if len(size) > 8 or int(size) > MAX_REQUEST_BYTES:
            raise HTTPException(status_code=413, detail="Photo must be 4 MiB or smaller.")

        async with request.form(max_files=1, max_fields=1, max_part_size=8192) as form:
            report_json, uploaded = form.get("report"), form.get("photo")
            if not isinstance(report_json, str) or not isinstance(uploaded, UploadFile):
                raise HTTPException(status_code=422, detail="Provide report JSON and one photo.")
            try:
                payload = NewReport.model_validate_json(report_json)
            except ValidationError:
                raise HTTPException(status_code=422, detail="Check the report description, observation time, category and pin.") from None
            content = await uploaded.read(MAX_PHOTO_BYTES + 1)
            photo = await run_in_threadpool(normalize_photo, content, uploaded.content_type)
            return await run_in_threadpool(store_report, payload, response, account, idempotency_key, photo)

    def list_for(account: ReportAccount, limit: int, offset: int):
        try:
            with engine.connect() as connection:
                return connection.execute(LIST_REPORTS, {
                    "account_id": account.id, "official": account.role == "official", "limit": limit, "offset": offset,
                }).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Reports unavailable") from None

    @router.get("/api/me/access")
    def get_access(account: Annotated[ReportAccount, Depends(authenticate)], response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return {"role": account.role}

    @router.get("/api/me/reports", response_model=list[Report])
    def list_my_reports(
        account: Annotated[ReportAccount, Depends(authenticate)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    ):
        if account.role != "citizen":
            raise HTTPException(status_code=403, detail="Citizen reporting access required")
        return list_for(account, limit, offset)

    @router.get("/api/reports", response_model=list[Report])
    def list_official_reports(
        account: Annotated[ReportAccount, Depends(authenticate)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    ):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        return list_for(account, limit, offset)

    @router.get("/api/cities/{city_id}/inspection-priority", response_model=list[InspectionPriority])
    def inspection_queue(
        city_id: str,
        account: Annotated[ReportAccount, Depends(authenticate)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
        cell: Annotated[str | None, Query(pattern=r"^8[89][0-9a-f]{13}$")] = None,
        category: Category | None = None,
    ):
        if account.role != "official":
            raise HTTPException(403, "Official review access required")
        if city_id != "IN-CH":
            raise HTTPException(404, "Pilot city not found")
        try:
            with engine.connect() as connection:
                if cell and not connection.execute(text("SELECT 1 FROM geo_cells WHERE city_id=:city AND h3_id=:cell"),
                                                   {"city": city_id, "cell": cell}).first():
                    raise HTTPException(404, "H3 cell is outside the loaded pilot grid")
                return connection.execute(PRIORITY_QUEUE, {
                    "city_id": city_id, "limit": limit, "offset": offset, "cell_id": cell, "category": category,
                }).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Inspection priority unavailable") from None

    @router.post("/api/reports/{report_id}/inspection-review", status_code=204)
    def inspect_report(
        report_id: UUID,
        payload: InspectionReview,
        account: Annotated[ReportAccount, Depends(authenticate)],
        idempotency_key: Annotated[UUID, Header()],
    ):
        if account.role != "official":
            raise HTTPException(403, "Official review access required")
        try:
            with engine.begin() as connection:
                save_inspection_review(connection, report_id, account.id, idempotency_key, payload)
        except SQLAlchemyError:
            raise HTTPException(503, "Inspection review could not be saved") from None

    @router.get("/api/cities/{city_id}/report-cell-counts")
    def get_report_cell_counts(city_id: str, account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")
        try:
            with engine.connect() as connection:
                counts = connection.execute(REPORT_CELL_COUNTS, {"city_id": city_id, "cell_id": None}).scalar_one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Report cell counts unavailable") from None
        if counts is None:
            raise HTTPException(status_code=404, detail="Load the Chandigarh detail grid first")
        return counts

    @router.get("/api/reports/{report_id}", response_model=Report)
    def get_report(report_id: UUID, account: Annotated[ReportAccount, Depends(authenticate)]):
        try:
            with engine.connect() as connection:
                report = connection.execute(GET_REPORT, {
                    "id": report_id, "account_id": account.id, "official": account.role == "official",
                }).mappings().one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Report unavailable") from None
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found")
        return report

    @router.get("/api/reports/{report_id}/nearby", response_model=NearbyReportPage)
    def get_nearby_reports(report_id: UUID, account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        try:
            with engine.connect() as connection:
                report = connection.execute(GET_INCIDENT_REPORT, {"id": report_id}).mappings().one_or_none()
                if report is None:
                    raise HTTPException(status_code=404, detail="Report not found")
                if report["status"] != "submitted" or report["verification_status"] == "rejected":
                    eligibility = "inactive"
                elif report["location"] is None:
                    eligibility = "missing_pin"
                elif report["category"] in (None, "other"):
                    eligibility = "missing_category"
                else:
                    eligibility = "eligible"
                candidates = []
                if eligibility == "eligible":
                    candidates = connection.execute(NEARBY_REPORTS, {
                        "id": report_id, "radius_m": NEARBY_RADIUS_M, "limit": NEARBY_LIMIT,
                    }).mappings().all()
                recent_events = connection.execute(INCIDENT_HISTORY, {"id": report_id}).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Nearby reports unavailable") from None
        concepts = infrastructure_concepts(report["description"])
        embedding_evidence = (
            report_embedder.evidence(report["description"], [row["description"] for row in candidates])
            if report_embedder is not None else [None] * len(candidates)
        )
        return {
            "report": report, "eligibility": eligibility, "radius_m": NEARBY_RADIUS_M,
            "candidates": [
                {**row, "similarity": concept_similarity(concepts, row["description"]), "embedding": embedding}
                for row, embedding in zip(candidates, embedding_evidence, strict=True)
            ],
            "recent_incident_events": recent_events,
        }

    @router.patch("/api/reports/{report_id}/incident", status_code=204)
    def decide_incident(
        report_id: UUID, payload: IncidentDecision,
        account: Annotated[ReportAccount, Depends(authenticate)],
        idempotency_key: Annotated[UUID, Header()],
    ):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        try:
            with engine.begin() as connection:
                record_incident_decision(connection, account.id, report_id, payload, idempotency_key, NEARBY_RADIUS_M)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Incident decision could not be saved") from None

    @router.get("/api/reports/{report_id}/photo")
    def get_photo(report_id: UUID, account: Annotated[ReportAccount, Depends(authenticate)]):
        try:
            with engine.connect() as connection:
                photo = connection.execute(text("""
                    SELECT photo.content, photo.sha256, photo.cloudinary_cloud_name, photo.cloudinary_public_id
                    FROM report_photos AS photo
                    JOIN citizen_reports AS report ON report.id = photo.report_id
                    WHERE report.id = :report_id AND (:official OR report.user_id = :account_id)
                """), {"report_id": report_id, "official": account.role == "official", "account_id": account.id}).one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Report photo unavailable") from None
        if photo is None:
            raise HTTPException(status_code=404, detail="Report photo not found")
        content = photo.content
        if photo.cloudinary_public_id:
            if cloudinary_photos is None or cloudinary_photos.cloud_name != photo.cloudinary_cloud_name:
                raise HTTPException(status_code=503, detail="Private photo storage is not configured for this asset")
            content = cloudinary_photos.read(photo.cloudinary_public_id, photo.sha256)
        return Response(content, media_type="image/jpeg", headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        })

    @router.patch("/api/reports/{report_id}/review", response_model=Report)
    def review(report_id: UUID, payload: ReviewDecision, account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        try:
            with engine.begin() as connection:
                previous = connection.execute(text("""
                    SELECT verification_status FROM citizen_reports WHERE id = :report_id FOR UPDATE
                """), {"report_id": report_id}).scalar_one_or_none()
                if previous is None:
                    raise HTTPException(status_code=404, detail="Report not found")
                if previous != payload.expected_status or previous == payload.decision:
                    raise HTTPException(status_code=409, detail="Report status changed or does not allow that decision")
                connection.execute(text("""
                    UPDATE citizen_reports SET verification_status = :decision WHERE id = :report_id
                """), {"report_id": report_id, "decision": payload.decision})
                connection.execute(text("""
                    INSERT INTO report_reviews (report_id, official_id, previous_status, decision, reason)
                    VALUES (:report_id, :official_id, :previous, :decision, :reason)
                """), {
                    "report_id": report_id, "official_id": account.id, "previous": previous,
                    "decision": payload.decision, "reason": payload.reason,
                })
                return connection.execute(GET_REPORT, {
                    "id": report_id, "official": True, "account_id": account.id,
                }).mappings().one()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Review could not be saved") from None

    return router
