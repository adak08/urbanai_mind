"""Early warnings application logic."""

from uuid import UUID
from sqlalchemy import text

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


def load_warning(connection, alert_id: UUID):
    return connection.execute(text(f"""
        SELECT {ALERT_FIELDS}, {CURRENT_REPORT_GROUPS} FROM early_warnings warning WHERE id = :id AND city_id = 'IN-CH'
    """), {"id": alert_id}).mappings().one_or_none()


def list_active_alerts(connection, params):
    return connection.execute(text(f"""
        SELECT {ALERT_FIELDS} FROM early_warnings
        WHERE city_id = 'IN-CH' AND status = 'active' AND expires_at > now()
            AND (:official OR category = 'station_pm25_anomaly')
        ORDER BY occurred_at DESC LIMIT 25
    """), params)


def list_review_alerts(connection, params):
    return connection.execute(text(f"""
        SELECT {ALERT_FIELDS}, {CURRENT_REPORT_GROUPS}, CASE WHEN status='active' AND expires_at <= now()
            THEN 'expired' ELSE status END AS effective_status,
            (SELECT jsonb_agg(jsonb_build_object(
            'action', review.action, 'reason', review.reason, 'reviewed_at', review.reviewed_at)
            ORDER BY review.reviewed_at, review.action) FROM early_warning_reviews AS review
            WHERE review.alert_id = warning.id) AS reviews
        FROM early_warnings AS warning WHERE city_id='IN-CH'
            AND ((status='active' AND expires_at > now()) = :active)
        ORDER BY occurred_at DESC, id LIMIT 50
    """), params)


def list_monitor_checks(connection):
    return connection.execute(text("""
        SELECT name, checked_at, status, counts, checked_at < now() - interval '30 minutes' AS stale
        FROM monitoring_checks ORDER BY name
    """))


def lock_active_alert(connection, params):
    return connection.execute(text("""
        SELECT id FROM early_warnings WHERE id=:id AND city_id='IN-CH'
            AND status='active' AND expires_at > now() FOR UPDATE
    """), params)


def record_review(connection, params):
    return connection.execute(text("""
        INSERT INTO early_warning_reviews (alert_id, official_id, reason, action)
        VALUES (:id, :actor, :reason, :action) ON CONFLICT DO NOTHING RETURNING alert_id
    """), params)


def retract_alert(connection, params):
    return connection.execute(text("UPDATE early_warnings SET status='retracted' WHERE id=:id"), params)
