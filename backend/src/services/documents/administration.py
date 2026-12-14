"""Administration application logic."""

from hashlib import sha256
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.services.documents.pdf_ingestion import extract_pdf, save_pdf

from backend.src.repositories.government_admin import audit, lock_source, set_visibility
from backend.src.schemas.government_admin import PdfUpload

from backend.src.repositories.government_admin import (
    latest_document,
    store_pdf_snapshot,
)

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
            latest = latest_document(connection, params).one_or_none()
            document_id = save_pdf(connection, payload.source_key, source, page_count, passages)
            if latest is not None and document_id < latest.id:
                raise HTTPException(409, "This file is an older version. Restore or upload the current PDF.")
            saved = store_pdf_snapshot(connection, {"id": document_id, "pdf": content})
            if saved.rowcount:
                audit(connection, document_id, actor_id, "indexed")
            set_visibility(connection, params, document_id, actor_id, True)
    except ValueError:
        raise HTTPException(409, "This PDF version already has a different indexed passage layout.") from None
    except SQLAlchemyError:
        raise HTTPException(503, "The government PDF could not be indexed.") from None
