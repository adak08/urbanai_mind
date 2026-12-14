"""Request orchestration for city profile."""

from typing import Annotated
from uuid import UUID
from zipfile import BadZipFile
from fastapi import Depends, HTTPException, Path, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from backend.src.services.ingestion.city_ingestion import publish, register, stage
from backend.src.schemas.city_ingestion import Category, Format, Rejection, Review, Source
from backend.src.schemas.ingestion_formats import Extraction
from backend.src.models.accounts import ReportAccount
from backend.src.dependencies.authorization import create_report_authenticator
from backend.src.repositories.city_profile import cell_profile, profile_records, profile_sources
from backend.src.services.ingestion.preview import snapshot_preview

from backend.src.repositories import city_ingestion as queries
from backend.src.repositories.city_ingestion import (
    list_snapshots,
    lock_source,
    mark_source_rejected,
    reject_snapshot,
    snapshot_payload,
    snapshot_source,
    source_adapter,
    use_repeatable_read,
)

def create_city_profile_handlers(engine, key):
    authenticate = create_report_authenticator(engine, key)

    def admin(account: Annotated[ReportAccount, Depends(authenticate)], response: Response):
        response.headers["Cache-Control"] = "no-store"
        if account.role != "admin":
            raise HTTPException(403, "Data administrator access required.")
        return account

    Auth = Annotated[ReportAccount, Depends(admin)]

    def profile():
        try:
            with engine.connect() as connection:
                return profile_sources(connection)
        except SQLAlchemyError:
            raise HTTPException(503, "City profile is unavailable.") from None

    def records(category: Category, cell: Annotated[str | None, Query(pattern=r"^8[89][0-9a-f]{13}$")] = None,
                spatial_only: bool = False, limit: Annotated[int, Query(ge=1, le=2500)] = 50):
        try:
            with engine.connect() as connection:
                rows = profile_records(connection, category, cell, spatial_only=spatial_only, limit=limit + 1)
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        except SQLAlchemyError:
            raise HTTPException(503, "City profile records are unavailable.") from None
        return {"status": "available" if rows else "missing", "limited": len(rows) > limit, "records": rows[:limit]}

    def cell_details(cell_id: Annotated[str, Path(pattern=r"^8[89][0-9a-f]{13}$")]):
        try:
            with engine.begin() as connection:
                use_repeatable_read(connection)
                return cell_profile(connection, cell_id)
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        except SQLAlchemyError:
            raise HTTPException(503, "City profile cell data is unavailable.") from None

    def list_sources(_account: Auth):
        with engine.connect() as connection:
            sources = queries.list_sources(connection).mappings()
            return [dict(row) for row in sources]

    def add_source(source: Source, account: Auth):
        try:
            with engine.begin() as connection:
                register(connection, source, account.id)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        return {"source_key": source.source_key}

    def snapshots(source_key: str, _account: Auth):
        with engine.connect() as connection:
            rows = list_snapshots(connection, {"source": source_key}).mappings()
            return [dict(row) for row in rows]

    def refresh(source_key: str, _account: Auth):
        from backend.src.services.ingestion.source_refresh import refresh_sources

        with engine.connect() as connection:
            adapter = source_adapter(connection, {"source": source_key}).scalar_one_or_none()
        if adapter != "osm-infrastructure":
            raise HTTPException(422, "No scheduled remote adapter is registered for this source.")
        return refresh_sources(engine, source_key=source_key)

    async def upload(source_key: str, format_name: Format, request: Request, _account: Auth):
        from backend.src.services.ingestion.formats import MAX_BYTES

        size = request.headers.get("content-length", "")
        if not size.isascii() or not size.isdecimal() or len(size) > 8:
            raise HTTPException(411, "A bounded content length is required.")
        if int(size) > MAX_BYTES + 8192:
            raise HTTPException(413, "The upload exceeds 16 MiB.")
        if not request.headers.get("content-type", "").startswith("multipart/form-data;"):
            raise HTTPException(415, "Use a multipart file and optional extraction settings.")
        async with request.form(max_files=1, max_fields=1, max_part_size=4096) as form:
            file = form.get("file")
            if not hasattr(file, "read"):
                raise HTTPException(422, "A file is required.")
            content = await file.read(MAX_BYTES + 1)
            options = form.get("options", "{}")

        def store():
            with engine.begin() as connection:
                row = source_adapter(connection, {"source": source_key}).one_or_none()
                if row is None:
                    raise HTTPException(404, "Unknown source.")
                if row.adapter is not None:
                    raise HTTPException(409, "Use the registered refresh adapter for this source.")
                return stage(connection, source_key, content, format_name, Extraction.model_validate_json(options))

        try:
            return {"snapshot_id": await run_in_threadpool(store)}
        except (ValidationError, ValueError, TypeError, KeyError, OSError, RuntimeError, BadZipFile) as error:
            raise HTTPException(422, "The file or extraction settings are invalid.") from error

    def preview(snapshot_id: UUID, _account: Auth, assist: bool = False):
        try:
            return snapshot_preview(engine, snapshot_id, assist)
        except (ValueError, OSError, KeyError) as error:
            raise HTTPException(422, "The snapshot could not be previewed with these settings.") from error

    def review(snapshot_id: UUID, payload: Review, account: Auth):
        try:
            with engine.begin() as connection:
                row = snapshot_payload(connection, {"id": snapshot_id}).mappings().one_or_none()
                if row is None:
                    raise LookupError
                known = None
                if row["adapter"]:
                    from backend.src.services.ingestion.source_refresh import known_snapshot_rows

                    known = known_snapshot_rows(row["adapter"], row["category"], row["raw"])
                publish(connection, snapshot_id, payload, account.id, known_rows=known, clip=row["adapter"] == "osm-infrastructure")
        except LookupError:
            raise HTTPException(404, "Unknown snapshot.") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except SQLAlchemyError:
            raise HTTPException(422, "Snapshot could not be published. Review geometry and mapping.") from None
        return {"snapshot_id": snapshot_id, "status": "published"}

    def reject(snapshot_id: UUID, payload: Rejection, account: Auth):
        with engine.begin() as connection:
            source = snapshot_source(connection, {"id": snapshot_id}).scalar_one_or_none()
            if source is None:
                raise HTTPException(404, "Unknown snapshot.")
            lock_source(connection, {"source": source})
            outcome = reject_snapshot(connection, {"id": snapshot_id, "note": payload.note, "actor": account.id})
            if not outcome.rowcount:
                raise HTTPException(409, "This snapshot already has a recorded review.")
            mark_source_rejected(connection, {"source": source, "id": snapshot_id})
        return {"snapshot_id": snapshot_id, "status": "rejected"}

    return {
        "profile": profile,
        "records": records,
        "cell_details": cell_details,
        "list_sources": list_sources,
        "add_source": add_source,
        "snapshots": snapshots,
        "refresh": refresh,
        "upload": upload,
        "preview": preview,
        "review": review,
        "reject": reject,
    }
