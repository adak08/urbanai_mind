"""Alert evidence, official review and deterministic anomaly screening."""

from math import isfinite
from statistics import mean, stdev
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, Security
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.report_access import bearer, create_report_authenticator


def anomaly_score(value: float, comparable: list[float]) -> float | None:
    if len(comparable) < 12 or not all(isfinite(item) and item >= 0 for item in (*comparable, value)):
        return None
    deviation = stdev(comparable)
    if deviation == 0:
        return None
    return (value - mean(comparable)) / deviation


ALERT_FIELDS = ("id, investigation_id, city_id, station_id, cell_id, incident_category, category, "
                "occurred_at, created_at, expires_at, status, evidence")
CURRENT_REPORT_GROUPS = """
    CASE WHEN category='verified_report_anomaly' THEN (
        SELECT count(DISTINCT COALESCE(r.incident_id,r.id))
        FROM citizen_reports r LEFT JOIN maintenance_tasks t ON t.incident_id=r.incident_id
        WHERE r.city_id=warning.city_id AND r.h3_id=warning.cell_id AND r.category=warning.incident_category
          AND r.verification_status='verified' AND r.status='submitted' AND COALESCE(t.status,'reopened') <> 'closed'
    ) END AS current_unresolved_groups
"""


class WarningReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$")]


def load_warning(connection, alert_id: UUID):
    return connection.execute(text(f"""
        SELECT {ALERT_FIELDS}, {CURRENT_REPORT_GROUPS} FROM early_warnings warning WHERE id = :id AND city_id = 'IN-CH'
    """), {"id": alert_id}).mappings().one_or_none()


def visible_warning(connection, alert_id: UUID, *, official: bool):
    warning = load_warning(connection, alert_id)
    return warning if warning and (official or warning.category == "station_pm25_anomaly") else None


def create_early_warnings_router(engine: Engine, signing_key: bytes | None) -> APIRouter:
    router = APIRouter()
    authenticate = create_report_authenticator(engine, signing_key)

    @router.get("/api/cities/IN-CH/early-warnings")
    def list_alerts(response: Response, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]):
        response.headers["Cache-Control"] = "no-store"
        official = bool(credentials and authenticate(credentials).role == "official")
        try:
            with engine.connect() as connection:
                records = connection.execute(text(f"""
                    SELECT {ALERT_FIELDS} FROM early_warnings
                    WHERE city_id = 'IN-CH' AND status = 'active' AND expires_at > now()
                        AND (:official OR category = 'station_pm25_anomaly')
                    ORDER BY occurred_at DESC LIMIT 25
                """), {"official": official}).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Early warnings are unavailable.") from None
        return {"alerts": [dict(record) for record in records],
                "coverage": "Station PM2.5 and verified report screening." if official else
                "Monitored Chandigarh PM2.5 stations with sufficient comparable observations."}

    @router.get("/api/cities/IN-CH/official-alert-review")
    def review_queue(response: Response, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
                     view: Literal["active", "history"] = "active"):
        response.headers["Cache-Control"] = "no-store"
        if authenticate(credentials).role != "official":
            raise HTTPException(403, "Official access required.")
        try:
            with engine.connect() as connection:
                rows = connection.execute(text(f"""
                    SELECT {ALERT_FIELDS}, {CURRENT_REPORT_GROUPS}, CASE WHEN status='active' AND expires_at <= now()
                        THEN 'expired' ELSE status END AS effective_status,
                        (SELECT jsonb_agg(jsonb_build_object(
                        'action', review.action, 'reason', review.reason, 'reviewed_at', review.reviewed_at)
                        ORDER BY review.reviewed_at, review.action) FROM early_warning_reviews AS review
                        WHERE review.alert_id = warning.id) AS reviews
                    FROM early_warnings AS warning WHERE city_id='IN-CH'
                        AND ((status='active' AND expires_at > now()) = :active)
                    ORDER BY occurred_at DESC, id LIMIT 50
                """), {"active": view == "active"}).mappings().all()
                checks = connection.execute(text("""
                    SELECT name, checked_at, status, counts, checked_at < now() - interval '30 minutes' AS stale
                    FROM monitoring_checks ORDER BY name
                """)).mappings().all()
        except SQLAlchemyError:
            raise HTTPException(503, "Alert review is unavailable.") from None
        return {"alerts": [dict(row) for row in rows], "checks": [dict(check) for check in checks]}

    @router.get("/api/cities/IN-CH/early-warnings/{alert_id}")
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
                alert = connection.execute(text("""
                    SELECT id FROM early_warnings WHERE id=:id AND city_id='IN-CH'
                        AND status='active' AND expires_at > now() FOR UPDATE
                """), {"id": alert_id}).scalar_one_or_none()
                if alert is None:
                    raise HTTPException(409, "Only an active warning can receive this review.")
                recorded = connection.execute(text("""
                    INSERT INTO early_warning_reviews (alert_id, official_id, reason, action)
                    VALUES (:id, :actor, :reason, :action) ON CONFLICT DO NOTHING RETURNING alert_id
                """), {"id": alert_id, "actor": account.id, "reason": request.reason, "action": action}).scalar_one_or_none()
                if recorded is None:
                    raise HTTPException(409, "This acknowledgement has already been recorded.")
                if action == "retracted":
                    connection.execute(text("UPDATE early_warnings SET status='retracted' WHERE id=:id"), {"id": alert_id})
        except SQLAlchemyError:
            raise HTTPException(503, "Warning review is unavailable.") from None

    @router.post("/api/cities/IN-CH/early-warnings/{alert_id}/retract", status_code=204)
    def retract_warning(alert_id: UUID, request: WarningReview,
                        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]):
        save_review(alert_id, request, credentials, "retracted")

    @router.post("/api/cities/IN-CH/early-warnings/{alert_id}/acknowledge", status_code=204)
    def acknowledge_warning(alert_id: UUID, request: WarningReview,
                            credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]):
        save_review(alert_id, request, credentials, "acknowledged")

    return router
