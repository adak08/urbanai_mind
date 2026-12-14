"""Request orchestration for reports."""

from typing import Annotated, Literal
from uuid import UUID
from fastapi import Depends, Header, HTTPException, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from backend.src.integrations.cloudinary import CloudinaryPhotos
from backend.src.schemas.incidents import IncidentDecision
from backend.src.services.reporting.incidents import record_incident_decision
from backend.src.schemas.inspection_priority import InspectionReview
from backend.src.services.reporting.inspection_priority import save_inspection_review
from backend.src.models.accounts import ReportAccount
from backend.src.dependencies.authorization import create_report_authenticator
from backend.src.services.reporting.embeddings import ReportEmbedder
from backend.src.services.storage.photos import MAX_PHOTO_BYTES, MAX_REQUEST_BYTES, normalize_photo
from backend.src.services.reporting.similarity import concept_similarity, infrastructure_concepts
from backend.src.schemas.reports import Category, NewReport, ReviewDecision
from backend.src.services.reporting.submission import store_report as submit_report
from backend.src.repositories.reports import NEARBY_LIMIT, NEARBY_RADIUS_M

from backend.src.repositories import reports as queries
from backend.src.repositories.reports import (
    incident_history,
    incident_report,
    list_reports,
    lock_review_status,
    nearby_reports,
    pilot_cell_exists,
    record_review,
    report_by_id,
    report_cell_counts,
    report_photo,
    update_review_status,
)

def create_reports_handlers(
    engine: Engine,
    signing_key: bytes | None,
    *,
    photo_storage: Literal["postgres", "cloudinary"] = "postgres",
    cloudinary_photos: CloudinaryPhotos | None = None,
    report_embedder: ReportEmbedder | None = None,
) -> dict:
    if photo_storage not in ("postgres", "cloudinary"):
        raise ValueError("REPORT_PHOTO_STORAGE must be postgres or cloudinary.")
    authenticate = create_report_authenticator(engine, signing_key)


    def store_report(payload, response, account, idempotency_key, photo=None):
        report, replayed = submit_report(
            engine, photo_storage, cloudinary_photos, payload, account, idempotency_key, photo,
        )
        if replayed:
            response.status_code = 200
        return report

    def submit(
        payload: NewReport,
        response: Response,
        account: Annotated[ReportAccount, Depends(authenticate)],
        idempotency_key: Annotated[UUID, Header()],
    ):
        return store_report(payload, response, account, idempotency_key)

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
                return list_reports(connection, {
                    "account_id": account.id, "official": account.role == "official", "limit": limit, "offset": offset,
                }).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Reports unavailable") from None

    def get_access(account: Annotated[ReportAccount, Depends(authenticate)], response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return {"role": account.role}

    def list_my_reports(
        account: Annotated[ReportAccount, Depends(authenticate)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    ):
        if account.role != "citizen":
            raise HTTPException(status_code=403, detail="Citizen reporting access required")
        return list_for(account, limit, offset)

    def list_official_reports(
        account: Annotated[ReportAccount, Depends(authenticate)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    ):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        return list_for(account, limit, offset)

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
                if cell and not pilot_cell_exists(connection, {"city": city_id, "cell": cell}).first():
                    raise HTTPException(404, "H3 cell is outside the loaded pilot grid")
                return queries.inspection_queue(connection, {
                    "city_id": city_id, "limit": limit, "offset": offset, "cell_id": cell, "category": category,
                }).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Inspection priority unavailable") from None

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

    def get_report_cell_counts(city_id: str, account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")
        try:
            with engine.connect() as connection:
                counts = report_cell_counts(connection, {"city_id": city_id, "cell_id": None}).scalar_one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Report cell counts unavailable") from None
        if counts is None:
            raise HTTPException(status_code=404, detail="Load the Chandigarh detail grid first")
        return counts

    def get_report(report_id: UUID, account: Annotated[ReportAccount, Depends(authenticate)]):
        try:
            with engine.connect() as connection:
                report = report_by_id(connection, {
                    "id": report_id, "account_id": account.id, "official": account.role == "official",
                }).mappings().one_or_none()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Report unavailable") from None
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found")
        return report

    def get_nearby_reports(report_id: UUID, account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        try:
            with engine.connect() as connection:
                report = incident_report(connection, {"id": report_id}).mappings().one_or_none()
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
                    candidates = nearby_reports(connection, {
                        "id": report_id, "radius_m": NEARBY_RADIUS_M, "limit": NEARBY_LIMIT,
                    }).mappings().all()
                recent_events = incident_history(connection, {"id": report_id}).mappings().all()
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

    def get_photo(report_id: UUID, account: Annotated[ReportAccount, Depends(authenticate)]):
        try:
            with engine.connect() as connection:
                photo = report_photo(connection, {"report_id": report_id, "official": account.role == "official", "account_id": account.id}).one_or_none()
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

    def review(report_id: UUID, payload: ReviewDecision, account: Annotated[ReportAccount, Depends(authenticate)]):
        if account.role != "official":
            raise HTTPException(status_code=403, detail="Official review access required")
        try:
            with engine.begin() as connection:
                previous = lock_review_status(connection, {"report_id": report_id}).scalar_one_or_none()
                if previous is None:
                    raise HTTPException(status_code=404, detail="Report not found")
                if previous != payload.expected_status or previous == payload.decision:
                    raise HTTPException(status_code=409, detail="Report status changed or does not allow that decision")
                update_review_status(connection, {"report_id": report_id, "decision": payload.decision})
                record_review(connection, {
                    "report_id": report_id, "official_id": account.id, "previous": previous,
                    "decision": payload.decision, "reason": payload.reason,
                })
                return report_by_id(connection, {
                    "id": report_id, "official": True, "account_id": account.id,
                }).mappings().one()
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Review could not be saved") from None

    return {
        "submit": submit,
        "submit_with_photo": submit_with_photo,
        "get_access": get_access,
        "list_my_reports": list_my_reports,
        "list_official_reports": list_official_reports,
        "inspection_queue": inspection_queue,
        "inspect_report": inspect_report,
        "get_report_cell_counts": get_report_cell_counts,
        "get_report": get_report,
        "get_nearby_reports": get_nearby_reports,
        "decide_incident": decide_incident,
        "get_photo": get_photo,
        "review": review,
    }
