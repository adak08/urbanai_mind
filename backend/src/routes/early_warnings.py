"""Alert evidence, official review and deterministic anomaly screening."""

from fastapi import APIRouter
from sqlalchemy import Engine


from backend.src.controllers.early_warnings import create_early_warnings_handlers


def create_early_warnings_router(engine: Engine, signing_key: bytes | None) -> APIRouter:
    router = APIRouter()
    handlers = create_early_warnings_handlers(engine, signing_key)
    router.add_api_route("/api/cities/IN-CH/early-warnings", handlers["list_alerts"], methods=["GET"])
    router.add_api_route("/api/cities/IN-CH/official-alert-review", handlers["review_queue"], methods=["GET"])
    router.add_api_route("/api/cities/IN-CH/early-warnings/{alert_id}", handlers["alert_details"], methods=["GET"])
    router.add_api_route("/api/cities/IN-CH/early-warnings/{alert_id}/retract", handlers["retract_warning"], methods=["POST"], status_code=204)
    router.add_api_route("/api/cities/IN-CH/early-warnings/{alert_id}/acknowledge", handlers["acknowledge_warning"], methods=["POST"], status_code=204)
    return router
