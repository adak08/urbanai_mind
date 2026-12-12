"""Admin-only upload and searchable visibility for Chandigarh government PDFs."""

from datetime import date
from hashlib import sha256
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, ValidationError, field_validator
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from backend.government_documents import SourceKey, is_official_pdf_url
from backend.government_ingestion import extract_pdf, save_pdf
from backend.report_access import ReportAccount, create_report_authenticator


MAX_UPLOAD = 4 * 1024 * 1024
MAX_MULTIPART = MAX_UPLOAD + 32 * 1024
MetadataText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250, pattern=r"^[^\x00]+$")]


class PdfUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: SourceKey
    title: MetadataText
    publisher: MetadataText
    source_version: MetadataText
    source_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)]
    financial_year: Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")] | None = None
    published_on: date | None = None
    reviewed: StrictBool
    ocr: StrictBool = False

    @field_validator("reviewed")
    @classmethod
    def confirm_review(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Confirm that you reviewed the official source.")
        return value

    @field_validator("source_url")
    @classmethod
    def official_source(cls, value: str) -> str:
        if not is_official_pdf_url(value):
            raise ValueError("Provide an official HTTPS PDF link.")
        return value


class Visibility(BaseModel):
    model_config = ConfigDict(extra="forbid")
    published: StrictBool


class AdminDocument(BaseModel):
    source_key: str
    title: str
    source_url: str
    page_count: int
    published: bool


LATEST_DOCUMENT = text("""
    SELECT id, sha256 FROM government_documents
    WHERE source_key = :source_key AND jurisdiction = 'IN-CH'
    ORDER BY id DESC LIMIT 1
""")
ADMIN_DOCUMENTS = text("""
    SELECT DISTINCT ON (document.source_key) document.source_key, document.title,
           document.source_url, document.page_count, hidden.source_key IS NULL AS published
    FROM government_documents AS document
    LEFT JOIN government_document_withdrawals AS hidden USING (source_key)
    WHERE document.jurisdiction = 'IN-CH'
    ORDER BY document.source_key, document.id DESC
""")


def lock_source(connection: Connection, key: str) -> dict:
    params = {"source_key": key}
    connection.execute(text("SELECT pg_advisory_xact_lock(15015, hashtext(:source_key))"), params)
    return params


def audit(connection: Connection, document_id: int, actor_id: UUID, action: str) -> None:
    connection.execute(text("""
        INSERT INTO government_document_events (document_id, actor_id, action)
        VALUES (:id, :actor, :action)
    """), {"id": document_id, "actor": actor_id, "action": action})


def set_visibility(connection: Connection, params: dict, document_id: int, actor_id: UUID, published: bool) -> None:
    statement = (
        "DELETE FROM government_document_withdrawals WHERE source_key = :source_key"
        if published else
        "INSERT INTO government_document_withdrawals (source_key) VALUES (:source_key) ON CONFLICT DO NOTHING"
    )
    if connection.execute(text(statement), params).rowcount:
        audit(connection, document_id, actor_id, "restored" if published else "withdrawn")


def index_upload(engine: Engine, payload: PdfUpload, content: bytes, actor_id: UUID) -> None:
    try:
        page_count, passages = extract_pdf(content, ocr=payload.ocr)
    except ImportError:
        raise HTTPException(503, "Install the PDF ingestion dependency before uploading.") from None
    except (ValueError, RuntimeError):
        raise HTTPException(422, "Use an unencrypted PDF with a usable text layer and at most 200 pages.") from None
    digest = sha256(content).hexdigest()
    source = payload.model_dump(mode="json", exclude={"source_key", "reviewed", "ocr"})
    source.update(overview_url=payload.source_url, jurisdiction="IN-CH", sha256=digest)
    try:
        with engine.begin() as connection:
            params = lock_source(connection, payload.source_key)
            latest = connection.execute(LATEST_DOCUMENT, params).one_or_none()
            document_id = save_pdf(connection, payload.source_key, source, page_count, passages)
            if latest is not None and document_id < latest.id:
                raise HTTPException(409, "This file is an older version. Restore or upload the current PDF.")
            saved = connection.execute(text("""
                INSERT INTO government_pdf_snapshots (document_id, pdf) VALUES (:id, :pdf) ON CONFLICT DO NOTHING
            """), {"id": document_id, "pdf": content})
            if saved.rowcount:
                audit(connection, document_id, actor_id, "indexed")
            set_visibility(connection, params, document_id, actor_id, True)
    except ValueError:
        raise HTTPException(409, "This PDF version already has a different indexed passage layout.") from None
    except SQLAlchemyError:
        raise HTTPException(503, "The government PDF could not be indexed.") from None


def create_government_admin_router(engine: Engine, key: bytes | None) -> APIRouter:
    authenticate = create_report_authenticator(engine, key)

    def require_admin(account: Annotated[ReportAccount, Depends(authenticate)], response: Response) -> ReportAccount:
        response.headers["Cache-Control"] = "no-store"
        if account.role != "admin":
            raise HTTPException(403, "Document administrator access required")
        return account

    router = APIRouter(prefix="/api/admin/government/documents")

    @router.get("", response_model=list[AdminDocument])
    def list_documents(account: Annotated[ReportAccount, Depends(require_admin)]):
        try:
            with engine.connect() as connection:
                return connection.execute(ADMIN_DOCUMENTS).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "The government index is unavailable.") from None

    @router.post("", status_code=204)
    async def upload_pdf(request: Request, account: Annotated[ReportAccount, Depends(require_admin)]):
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
            raise HTTPException(415, "Use multipart form data for the document upload.")
        size = request.headers.get("content-length", "")
        if not size.isascii() or not size.isdecimal():
            raise HTTPException(411, "A content length is required.")
        if len(size) > 8 or int(size) > MAX_MULTIPART:
            raise HTTPException(413, "PDF must be 4 MiB or smaller.")
        async with request.form(max_files=1, max_fields=1, max_part_size=8192) as form:
            metadata, pdf = form.get("metadata"), form.get("pdf")
            if not isinstance(metadata, str) or not isinstance(pdf, UploadFile):
                raise HTTPException(422, "Provide metadata and one PDF.")
            try:
                payload = PdfUpload.model_validate_json(metadata)
            except ValidationError:
                raise HTTPException(422, "Check the document fields, official PDF link, and review confirmation.") from None
            content = await pdf.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            raise HTTPException(413, "PDF must be 4 MiB or smaller.")
        await run_in_threadpool(index_upload, engine, payload, content, account.id)

    @router.patch("/{source_key}/visibility", status_code=204)
    def change_visibility(source_key: SourceKey, payload: Visibility, account: Annotated[ReportAccount, Depends(require_admin)]):
        try:
            with engine.begin() as connection:
                params = lock_source(connection, source_key)
                latest = connection.execute(LATEST_DOCUMENT, params).one_or_none()
                if latest is None:
                    raise HTTPException(404, "Government PDF not found.")
                set_visibility(connection, params, latest.id, account.id, payload.published)
        except SQLAlchemyError:
            raise HTTPException(503, "The government index is unavailable.") from None

    return router
