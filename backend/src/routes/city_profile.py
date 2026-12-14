"""Public city evidence and admin-only ingestion review."""

from fastapi import APIRouter


from backend.src.controllers.city_profile import create_city_profile_handlers


def create_city_profile_router(engine, key):
    router = APIRouter()
    prefix = "/api/admin/city-ingestion"
    handlers = create_city_profile_handlers(engine, key)
    router.add_api_route("/api/cities/IN-CH/profile", handlers["profile"], methods=["GET"])
    router.add_api_route("/api/cities/IN-CH/profile/records", handlers["records"], methods=["GET"])
    router.add_api_route("/api/cities/IN-CH/profile/cells/{cell_id}", handlers["cell_details"], methods=["GET"])
    router.add_api_route(prefix + "/sources", handlers["list_sources"], methods=["GET"])
    router.add_api_route(prefix + "/sources", handlers["add_source"], methods=["POST"], status_code=201)
    router.add_api_route(prefix + "/sources/{source_key}/snapshots", handlers["snapshots"], methods=["GET"])
    router.add_api_route(prefix + "/sources/{source_key}/refresh", handlers["refresh"], methods=["POST"])
    router.add_api_route(prefix + "/sources/{source_key}/snapshots", handlers["upload"], methods=["POST"], status_code=201)
    router.add_api_route(prefix + "/snapshots/{snapshot_id}/preview", handlers["preview"], methods=["GET"])
    router.add_api_route(prefix + "/snapshots/{snapshot_id}/review", handlers["review"], methods=["POST"])
    router.add_api_route(prefix + "/snapshots/{snapshot_id}/reject", handlers["reject"], methods=["POST"])
    return router
