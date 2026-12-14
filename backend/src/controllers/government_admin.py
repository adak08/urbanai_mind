"""Request orchestration for government admin."""

from typing import Annotated
from fastapi import Depends, HTTPException, Request, Response
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from backend.src.schemas.government_documents import SourceKey
from backend.src.models.accounts import ReportAccount
from backend.src.dependencies.authorization import create_report_authenticator
from backend.src.repositories.government_admin import lock_source, set_visibility
from backend.src.schemas.government_admin import PdfUpload, Visibility
from backend.src.services.documents.administration import index_upload
MAX_UPLOAD = 4 * 1024 * 1024
MAX_MULTIPART = MAX_UPLOAD + 32 * 1024

from backend.src.repositories.government_admin import (
    latest_document,
    list_admin_documents,
)

def create_government_admin_handlers(engine: Engine, key: bytes | None) -> dict:
    authenticate = create_report_authenticator(engine, key)

    def require_admin(account: Annotated[ReportAccount, Depends(authenticate)], response: Response) -> ReportAccount:
        response.headers["Cache-Control"] = "no-store"
        if account.role != "admin":
            raise HTTPException(403, "Document administrator access required")
        return account


    def list_documents(account: Annotated[ReportAccount, Depends(require_admin)]):
        try:
            with engine.connect() as connection:
                return list_admin_documents(connection).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "The government index is unavailable.") from None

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

    def change_visibility(source_key: SourceKey, payload: Visibility, account: Annotated[ReportAccount, Depends(require_admin)]):
        try:
            with engine.begin() as connection:
                params = lock_source(connection, source_key)
                latest = latest_document(connection, params).one_or_none()
                if latest is None:
                    raise HTTPException(404, "Government PDF not found.")
                set_visibility(connection, params, latest.id, account.id, payload.published)
        except SQLAlchemyError:
            raise HTTPException(503, "The government index is unavailable.") from None

    return {
        "list_documents": list_documents,
        "upload_pdf": upload_pdf,
        "change_visibility": change_visibility,
    }
