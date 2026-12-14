"""Read-only retrieval from the indexed, public Chandigarh PDF corpus."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.services.reporting.embeddings import ReportEmbedder

from backend.src.schemas.government_documents import GovernmentAnswer, GovernmentDocument, GovernmentQuestion
from backend.src.services.documents.retrieval import search_government_documents

from backend.src.repositories.government_documents import (
    list_available_documents,
)

def create_government_router(engine: Engine, embedder: ReportEmbedder | None = None) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cities/IN-CH/government/documents", response_model=list[GovernmentDocument])
    def list_government_documents():
        try:
            with engine.connect() as connection:
                return list_available_documents(connection).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Government document index unavailable") from None

    @router.post("/api/cities/IN-CH/government/ask", response_model=GovernmentAnswer)
    def ask_government(question: GovernmentQuestion):
        try:
            return search_government_documents(engine, question, embedder)
        except SQLAlchemyError:
            raise HTTPException(503, "Government document search unavailable") from None

    return router
