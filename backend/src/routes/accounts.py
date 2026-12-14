"""Email, password and device-session endpoints backed by PostgreSQL."""

from fastapi import APIRouter, Response


from backend.src.config.accounts import account_mail_transport
from backend.src.controllers.accounts import create_account_handlers


def create_account_router(engine, signing_key):
    router = APIRouter(prefix="/api/account")
    handlers = create_account_handlers(engine, signing_key)

    @router.get("/mail-mode")
    def mail_mode(response: Response) -> dict[str, bool]:
        response.headers["Cache-Control"] = "private, no-store"
        return {"local_capture": account_mail_transport() == "capture"}

    router.add_api_route("/register", handlers["register"], methods=["POST"], status_code=202)
    router.add_api_route("/forgot", handlers["forgot"], methods=["POST"], status_code=202)
    router.add_api_route("/password/{purpose}", handlers["finish_password"], methods=["POST"])
    router.add_api_route("/login", handlers["login"], methods=["POST"])
    router.add_api_route("/mfa", handlers["mfa"], methods=["POST"])
    router.add_api_route("/refresh", handlers["refresh"], methods=["POST"])
    router.add_api_route("/logout", handlers["logout"], methods=["POST"], status_code=204)
    router.add_api_route("/profile", handlers["profile"], methods=["GET"])
    router.add_api_route("/profile", handlers["change_profile"], methods=["PATCH"], status_code=204)
    router.add_api_route("/sessions", handlers["sessions"], methods=["GET"])
    router.add_api_route("/sessions/{session_id}", handlers["revoke"], methods=["DELETE"], status_code=204)
    router.add_api_route("/sessions", handlers["logout_everywhere"], methods=["DELETE"], status_code=204)
    router.add_api_route("/password-change", handlers["change_password"], methods=["POST"], status_code=204)
    router.add_api_route("/admin/invite", handlers["invite"], methods=["POST"], status_code=202)
    router.add_api_route("/admin/accounts/{account_id}", handlers["suspend"], methods=["PATCH"], status_code=204)
    router.add_api_route("/admin/accounts/{account_id}/role", handlers["change_role"], methods=["PATCH"], status_code=204)
    router.add_api_route("/admin/audit", handlers["recent_audit"], methods=["GET"])
    router.add_api_route("/admin/health", handlers["account_health"], methods=["GET"])
    router.add_api_route("/admin/accounts", handlers["list_accounts"], methods=["GET"])
    router.add_api_route("/notifications", handlers["notifications"], methods=["GET"])
    router.add_api_route("/notifications/{notification_id}", handlers["mark_read"], methods=["PATCH"], status_code=204)
    return router
