"""Admin-only upload and searchable visibility for Chandigarh government PDFs."""

from fastapi import APIRouter
from sqlalchemy import Engine

from backend.src.controllers.government_admin import create_government_admin_handlers
from backend.src.schemas.government_admin import AdminDocument


def create_government_admin_router(engine: Engine, key: bytes | None) -> APIRouter:
    router = APIRouter(prefix="/api/admin/government/documents")
    handlers = create_government_admin_handlers(engine, key)
    router.add_api_route("", handlers["list_documents"], methods=["GET"], response_model=list[AdminDocument])
    router.add_api_route("", handlers["upload_pdf"], methods=["POST"], status_code=204)
    router.add_api_route("/{source_key}/visibility", handlers["change_visibility"], methods=["PATCH"], status_code=204)
    return router
