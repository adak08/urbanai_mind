"""Official-only what-if snapshots and approved internal maintenance workflow."""

from fastapi import APIRouter
from sqlalchemy import Engine


from backend.src.controllers.maintenance import create_maintenance_handlers


def create_maintenance_router(engine: Engine, signing_key: bytes | None) -> APIRouter:
    router = APIRouter(prefix="/api/maintenance")
    handlers = create_maintenance_handlers(engine, signing_key)
    router.add_api_route("/summary", handlers["maintenance_summary"], methods=["GET"])
    router.add_api_route("/scenarios", handlers["scenario"], methods=["POST"], status_code=201)
    router.add_api_route("/scenarios/{scenario_id}", handlers["read_scenario"], methods=["GET"])
    router.add_api_route("/incidents/{incident_id}/draft", handlers["draft"], methods=["GET"])
    router.add_api_route("/tasks", handlers["tasks"], methods=["GET"])
    router.add_api_route("/tasks", handlers["approve"], methods=["POST"], status_code=201)
    router.add_api_route("/tasks/{task_id}", handlers["transition"], methods=["PATCH"])
    router.add_api_route("/reports/{report_id}/feedback", handlers["submit_feedback"], methods=["POST"])
    router.add_api_route("/feedback", handlers["feedback_queue"], methods=["GET"])
    router.add_api_route("/feedback/{feedback_id}", handlers["review_feedback"], methods=["PATCH"], status_code=204)
    return router
