"""Citizen report submission and idempotent photo storage."""

from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from backend.src.models.accounts import ReportAccount
from backend.src.repositories.reports import lock_report_account, recent_report_count
from backend.src.schemas.reports import NewReport

from backend.src.repositories.reports import (
    insert_report,
    insert_report_photo,
    locate_report,
    report_replay,
)


def store_report(
    engine, photo_storage, cloudinary_photos,
    payload: NewReport,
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
            lock_report_account(connection, account.id)
            existing = report_replay(connection, params).mappings().one_or_none()
            if existing:
                if existing["request_sha256"] != digest:
                    raise HTTPException(status_code=409, detail="Idempotency key is already used by a different report")
                return existing, True

            count = recent_report_count(connection, account.id)
            if count >= 10:
                raise HTTPException(status_code=429, detail="Report submission rate limit reached", headers={"Retry-After": "600"})

            h3_id = None
            if pin:
                location = locate_report(connection, coordinates).one_or_none()
                if location is None:
                    raise HTTPException(status_code=503, detail="Chandigarh pilot boundary unavailable")
                if not location.covered:
                    raise HTTPException(status_code=422, detail="Pin must be inside the approximate Chandigarh pilot boundary")
                if not location.h3_id:
                    raise HTTPException(status_code=503, detail="Chandigarh detail grid unavailable at this pin")
                h3_id = location.h3_id

            report = insert_report(connection, {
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
                insert_report_photo(connection, {
                    "report_id": report["id"], "content": None if public_id else content,
                    "sha256": photo_digest, "cloud_name": cloud_name, "public_id": public_id,
                })
                return {**report, "has_photo": True}, False
            return report, False
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Report could not be stored") from None
