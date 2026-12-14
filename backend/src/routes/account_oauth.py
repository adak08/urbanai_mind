"""Optional citizen Google OIDC using Authlib and fixed provider endpoints."""

from fastapi import APIRouter


from backend.src.controllers.account_oauth import create_oauth_handlers


def create_oauth_router(engine):
    router = APIRouter(prefix="/api/account/google")
    handlers = create_oauth_handlers(engine)
    router.add_api_route("/status", handlers["status"], methods=["GET"])
    router.add_api_route("/start", handlers["start"], methods=["POST"])
    router.add_api_route("/finish", handlers["finish"], methods=["POST"])
    return router
