"""Health endpoints shared by local and deployed API processes."""

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from backend.src.repositories.health import migration_revision, ping_database


def create_health_router(engine):
    router = APIRouter()

    @router.get("/health")
    def health() -> dict[str, str]:
        try:
            ping_database(engine)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None
        return {"status": "ok"}

    @router.get("/health/live")
    def live():
        return {"status": "ok"}

    @router.get("/health/ready")
    def ready():
        try:
            if migration_revision(engine) != "0032":
                raise HTTPException(503, "Database migration required")
        except SQLAlchemyError:
            raise HTTPException(503, "Database unavailable") from None
        return {"status": "ready"}

    return router
