"""Request orchestration for early warnings."""

from typing import Annotated, Literal
from uuid import UUID
from fastapi import HTTPException, Response, Security
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.dependencies.authorization import bearer, create_report_authenticator
from backend.src.schemas.early_warnings import WarningReview
from backend.src.services.monitoring.warnings import visible_warning

from backend.src.repositories.early_warnings import (
    list_active_alerts,
    list_monitor_checks,
    list_review_alerts,
    lock_active_alert,
    record_review,
    retract_alert,
)

def create_early_warnings_handlers(engine: Engine, signing_key: bytes | None) -> dict:
    authenticate = create_report_authenticator(engine, signing_key)

    def list_alerts(response: Response, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]):
        response.headers["Cache-Control"] = "no-store"
        official = bool(credentials and authenticate(credentials).role == "official")
        try:
            with engine.connect() as connection:
                records = list_active_alerts(connection, {"official": official}).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Early warnings are unavailable.") from None
        return {"alerts": [dict(record) for record in records],
                "coverage": "Station PM2.5 and verified report screening." if official else
                "Monitored Chandigarh PM2.5 stations with sufficient comparable observations."}

    def review_queue(response: Response, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
                     view: Literal["active", "history"] = "active"):
        response.headers["Cache-Control"] = "no-store"
        if authenticate(credentials).role != "official":
            raise HTTPException(403, "Official access required.")
        try:
            with engine.connect() as connection:
                rows = list_review_alerts(connection, {"active": view == "active"}).mappings().all()
                checks = list_monitor_checks(connection).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Alert review is unavailable.") from None
        return {"alerts": [dict(row) for row in rows], "checks": [dict(check) for check in checks]}

    def alert_details(
        alert_id: UUID, response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    ):
        response.headers["Cache-Control"] = "no-store"
        official = bool(credentials and authenticate(credentials).role == "official")
        try:
            with engine.connect() as connection:
                record = visible_warning(connection, alert_id, official=official)
        except SQLAlchemyError:
            raise HTTPException(503, "Early warnings are unavailable.") from None
        if record is None:
            raise HTTPException(404, "Alert unavailable.")
        result = dict(record)
        return result

    def save_review(alert_id, request, credentials, action):
        account = authenticate(credentials)
        if account.role != "official":
            raise HTTPException(403, "Official access required.")
        try:
            with engine.begin() as connection:
                alert = lock_active_alert(connection, {"id": alert_id}).scalar_one_or_none()
                if alert is None:
                    raise HTTPException(409, "Only an active warning can receive this review.")
                recorded = record_review(connection, {"id": alert_id, "actor": account.id, "reason": request.reason, "action": action}).scalar_one_or_none()
                if recorded is None:
                    raise HTTPException(409, "This acknowledgement has already been recorded.")
                if action == "retracted":
                    retract_alert(connection, {"id": alert_id})
        except SQLAlchemyError:
            raise HTTPException(503, "Warning review is unavailable.") from None

    def retract_warning(alert_id: UUID, request: WarningReview,
                        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]):
        save_review(alert_id, request, credentials, "retracted")

    def acknowledge_warning(alert_id: UUID, request: WarningReview,
                            credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]):
        save_review(alert_id, request, credentials, "acknowledged")

    return {
        "list_alerts": list_alerts,
        "review_queue": review_queue,
        "alert_details": alert_details,
        "retract_warning": retract_warning,
        "acknowledge_warning": acknowledge_warning,
    }
