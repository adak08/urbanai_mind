"""Incidents application logic."""

from sqlalchemy import text

INCIDENT_HISTORY = text("""
    SELECT request_id, report_id, candidate_id, official_id, action, reason, previous_incident_id,
           previous_candidate_incident_id, incident_id, occurred_at
    FROM incident_link_events
    WHERE report_id = :id OR candidate_id = :id
    ORDER BY occurred_at DESC, request_id DESC LIMIT 30
""")


LOCK_REPORTS = text("""
    SELECT id, city_id, category, incident_id, incident_version, status, verification_status, geom IS NOT NULL AS has_pin
    FROM citizen_reports
    WHERE id = :id OR id = :candidate_id
    ORDER BY id FOR UPDATE
""")


COMPATIBLE_PINS = text("""
    SELECT EXISTS (
        SELECT 1 FROM citizen_reports AS source JOIN citizen_reports AS candidate
            ON source.city_id = candidate.city_id AND source.category = candidate.category
        WHERE source.id = :id AND candidate.id = :candidate_id
            AND source.category <> 'other' AND source.status = 'submitted'
            AND candidate.status = 'submitted' AND source.verification_status <> 'rejected'
            AND candidate.verification_status <> 'rejected'
            AND ST_DWithin(CAST(source.geom AS geography), CAST(candidate.geom AS geography), :radius_m)
    )
""")


ASSIGN_INCIDENT = text("""
    UPDATE citizen_reports SET incident_id = :incident_id, incident_version = incident_version + 1
    WHERE id = :id AND incident_id IS DISTINCT FROM :incident_id
""")


def lock_incident_request(connection, params):
    return connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), params)


def incident_replay(connection, params):
    return connection.execute(text("""
        SELECT official_id, report_id, request_sha256 FROM incident_link_events
        WHERE request_id = :request_id
    """), params)


def lock_reports(connection, params):
    return connection.execute(LOCK_REPORTS, params)


def lock_canonical_incident(connection, params):
    return connection.execute(text("SELECT 1 FROM incidents WHERE id=:id FOR UPDATE"), params)


def incident_has_task(connection, params):
    return connection.execute(text("SELECT 1 FROM maintenance_tasks WHERE incident_id=:id"), params)


def compatible_pins(connection, params):
    return connection.execute(COMPATIBLE_PINS, params)


def insert_incident(connection, params):
    return connection.execute(text("""
        INSERT INTO incidents (id, city_id, category) VALUES (:id, :city_id, :category)
    """), params)


def assign_incident(connection, params):
    return connection.execute(ASSIGN_INCIDENT, params)


def record_incident_event(connection, params):
    return connection.execute(text("""
        INSERT INTO incident_link_events (
            request_id, request_sha256, report_id, candidate_id, official_id, action, reason,
            previous_incident_id, previous_candidate_incident_id, incident_id
        ) VALUES (
            :request_id, :digest, :id, :candidate_id, :official_id, :action, :reason,
            :previous, :previous_candidate, :incident_id
        )
    """), params)
