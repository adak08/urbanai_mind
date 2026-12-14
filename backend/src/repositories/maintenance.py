"""Maintenance application logic."""

from sqlalchemy import text

from backend.src.repositories.inspection_priority import PRIORITY_QUEUE

ELIGIBLE = text("""
    SELECT incident.id, incident.category, array_agg(DISTINCT report.h3_id)
        FILTER (WHERE report.h3_id IS NOT NULL) AS cells
    FROM incidents AS incident
    JOIN citizen_reports AS report ON report.incident_id = incident.id
    LEFT JOIN maintenance_tasks AS task ON task.incident_id = incident.id
    WHERE incident.city_id = 'IN-CH' AND report.city_id = incident.city_id
      AND report.status = 'submitted' AND report.verification_status = 'verified'
      AND COALESCE(task.status, 'reopened') <> 'closed'
      AND (CAST(:incident_id AS uuid) IS NULL OR incident.id = :incident_id)
      AND (CAST(:cell_id AS text) IS NULL OR EXISTS(
          SELECT 1 FROM geo_cells AS cell WHERE cell.city_id = incident.city_id AND cell.h3_id = :cell_id
            AND ST_Covers(cell.geom, report.geom)
      ))
    GROUP BY incident.id, incident.category ORDER BY incident.id
    LIMIT 10001
""")


LOCK_TASK = text("SELECT status, version FROM maintenance_tasks WHERE id=:id FOR UPDATE")


MAINTENANCE_SUMMARY = text("""
    WITH boundaries AS (
        SELECT statement_timestamp() AS snapshot_at,
               statement_timestamp() - INTERVAL '720 hours' AS recent_start,
               statement_timestamp() - INTERVAL '1440 hours' AS previous_start
    ), backlog AS (
        SELECT incident.category, count(*) AS unresolved_incidents,
               count(*) FILTER (WHERE task.status = 'resolution_pending') AS awaiting_resolution_review
        FROM incidents AS incident
        LEFT JOIN maintenance_tasks AS task ON task.incident_id = incident.id
        WHERE incident.city_id = 'IN-CH' AND task.status IS DISTINCT FROM 'closed'
          AND EXISTS (
              SELECT 1 FROM citizen_reports AS report
              WHERE report.incident_id = incident.id AND report.city_id = incident.city_id
                AND report.status = 'submitted' AND report.verification_status = 'verified'
          )
        GROUP BY incident.category
    ), activity AS (
        SELECT count(*) FILTER (WHERE event.next_status='closed' AND event.occurred_at >= boundaries.recent_start) AS recent_closures,
               count(*) FILTER (WHERE event.next_status='closed' AND event.occurred_at < boundaries.recent_start) AS previous_closures,
               count(*) FILTER (WHERE event.next_status='reopened' AND event.occurred_at >= boundaries.recent_start) AS recent_reopenings,
               count(*) FILTER (WHERE event.next_status='reopened' AND event.occurred_at < boundaries.recent_start) AS previous_reopenings
        FROM maintenance_events AS event
        JOIN maintenance_tasks AS task ON task.id = event.task_id
        JOIN incidents AS incident ON incident.id = task.incident_id
        CROSS JOIN boundaries
        WHERE incident.city_id='IN-CH' AND event.next_status IN ('closed','reopened')
          AND event.occurred_at >= boundaries.previous_start AND event.occurred_at < boundaries.snapshot_at
    )
    SELECT boundaries.*, activity.*,
           COALESCE((SELECT jsonb_agg(to_jsonb(backlog) ORDER BY unresolved_incidents DESC, category) FROM backlog), '[]'::jsonb) AS backlog
    FROM boundaries CROSS JOIN activity
""")


def limit_summary_query(connection):
    return connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))


def get_summary(connection):
    return connection.execute(MAINTENANCE_SUMMARY)


def get_scenario(connection, params):
    return connection.execute(text("""
        SELECT created_at, snapshot FROM maintenance_scenarios WHERE id=:id AND official_id=:actor
    """), params)


def list_tasks(connection):
    return connection.execute(text("""
        SELECT task.id, task.incident_id, task.assigned_to, task.status, task.version, task.updated_at,
               coalesce(history.events, '[]'::jsonb) AS recent_events
        FROM maintenance_tasks task
        LEFT JOIN LATERAL (
            SELECT jsonb_agg(to_jsonb(event) ORDER BY event.version) AS events FROM (
                SELECT version, next_status, occurred_at, reason FROM maintenance_events
                WHERE task_id=task.id ORDER BY version DESC LIMIT 12
            ) event
        ) history ON true
        ORDER BY task.updated_at DESC, task.id LIMIT 50
    """))


def unresolved_cell_counts(connection):
    return connection.execute(text("""
        SELECT report.h3_id, count(DISTINCT incident.id) AS unresolved_incidents
        FROM incidents AS incident JOIN citizen_reports AS report ON report.incident_id=incident.id
        LEFT JOIN maintenance_tasks AS task ON task.incident_id=incident.id
        WHERE incident.city_id='IN-CH' AND report.status='submitted'
          AND report.verification_status='verified' AND report.h3_id IS NOT NULL
          AND COALESCE(task.status, 'reopened') <> 'closed'
        GROUP BY report.h3_id ORDER BY report.h3_id
    """))


def lock_incident(connection, params):
    return connection.execute(text("SELECT 1 FROM incidents WHERE id=:id FOR UPDATE"), params)


def eligible_incident(connection, params):
    return connection.execute(ELIGIBLE, params)


def official_assignee(connection, params):
    return connection.execute(text("""
        SELECT id FROM report_accounts WHERE id=:assignee AND role='official'
    """), params)


def create_task(connection, params):
    return connection.execute(text("""
        INSERT INTO maintenance_tasks (id, incident_id, assigned_to, status)
        VALUES (:id, :incident, :assignee, 'assigned')
        ON CONFLICT (incident_id) DO NOTHING RETURNING id
    """), params)


def create_task_event(connection, params):
    return connection.execute(text("""
        INSERT INTO maintenance_events (task_id, version, actor_id, next_status, reason)
        VALUES (:task, 1, :actor, 'assigned', :reason)
    """), params)


def owned_report_for_feedback(connection, params):
    return connection.execute(text("""
        SELECT incident_id, status, verification_status FROM citizen_reports
        WHERE id=:report AND user_id=:actor AND city_id='IN-CH' FOR UPDATE
    """), params)


def lock_feedback_task(connection, params):
    return connection.execute(text("""
        SELECT id, status, version FROM maintenance_tasks WHERE incident_id=:incident FOR UPDATE
    """), params)


def prior_feedback(connection, params):
    return connection.execute(text("""
        SELECT id, outcome, note FROM maintenance_feedback
        WHERE report_id=:report AND task_id=:task AND closure_version=:closure_version
    """), params)


def insert_feedback(connection, params):
    return connection.execute(text("""
        INSERT INTO maintenance_feedback (id, report_id, task_id, closure_version, submitted_by, outcome, note)
        VALUES (:id, :report, :task, :closure_version, :actor, :outcome, :note) RETURNING id
    """), params)


def list_pending_feedback(connection):
    return connection.execute(text("""
        SELECT feedback.id, feedback.report_id, feedback.task_id, feedback.outcome, feedback.note,
               feedback.submitted_at, report.category, report.h3_id,
               (feedback.outcome = 'still_present' AND task.status = 'closed'
                AND task.version = feedback.closure_version AND report.incident_id IS NOT DISTINCT FROM task.incident_id
                AND report.status = 'submitted' AND report.verification_status = 'verified') AS can_reopen
        FROM maintenance_feedback AS feedback
        JOIN maintenance_tasks AS task ON task.id = feedback.task_id
        JOIN citizen_reports AS report ON report.id = feedback.report_id
        WHERE feedback.decision IS NULL ORDER BY feedback.submitted_at, feedback.id LIMIT 50
    """))


def lock_feedback(connection, params):
    return connection.execute(text("""
        SELECT task_id, report_id, closure_version, outcome, decision
        FROM maintenance_feedback WHERE id=:id FOR UPDATE
    """), params)


def check_feedback_evidence(connection, params):
    return connection.execute(text("""
        SELECT report.id FROM citizen_reports AS report JOIN maintenance_tasks AS task
            ON task.incident_id = report.incident_id
        WHERE report.id=:report AND task.id=:task AND report.status='submitted'
            AND report.verification_status='verified' FOR UPDATE OF report
    """), params)


def record_feedback_review(connection, params):
    return connection.execute(text("""
        UPDATE maintenance_feedback SET decision=:decision, reviewer_id=:actor,
            review_note=:note, reviewed_at=now() WHERE id=:id
    """), params)


def scenario_cell(connection, params):
    return connection.execute(text("""
        SELECT h3_id FROM geo_cells WHERE city_id = 'IN-CH' AND h3_id = :cell
    """), params)


def scenario_eligible_incidents(connection, params):
    return connection.execute(ELIGIBLE, params)


def scenario_priority_queue(connection, params):
    return connection.execute(PRIORITY_QUEUE, params)


def insert_scenario(connection, params):
    return connection.execute(text("""
        INSERT INTO maintenance_scenarios (id, official_id, snapshot)
        VALUES (:id, :actor, CAST(:snapshot AS jsonb)) RETURNING created_at
    """), params)


def lock_task(connection, params):
    return connection.execute(LOCK_TASK, params)


def update_task_status(connection, params):
    return connection.execute(text("""
        UPDATE maintenance_tasks SET status=:status, version=:version, updated_at=now() WHERE id=:id
    """), params)


def insert_transition_event(connection, params):
    return connection.execute(text("""
        INSERT INTO maintenance_events (task_id, version, actor_id, previous_status, next_status, reason, evidence)
        VALUES (:id, :version, :actor, :previous, :status, :reason, :evidence)
    """), params)
