"""Monitoring application logic."""

from sqlalchemy import text

from backend.src.repositories.inspection_priority import PRIORITY_SCORES

BASELINE = text("""
    WITH observations AS (
        SELECT observed_at,value,'worker' AS source, retrieved_at
        FROM monitoring_pm25 WHERE station_id=:station AND sensor_id=:sensor
            AND averaging_period_minutes IS NOT DISTINCT FROM CAST(:period AS integer)
        UNION ALL
        SELECT r.observed_at,r.concentration_ug_m3 AS value,'archive' AS source,s.retrieved_at
        FROM pm25_samples s JOIN pm25_readings r ON r.sample_sha256=s.sha256
        WHERE s.city_id='IN-CH' AND s.location_id=:station AND s.sensor_id=:sensor AND CAST(:period AS integer) IS NULL
    )
    SELECT DISTINCT ON (CAST(observed_at AT TIME ZONE 'UTC' AS date)) value, source
    FROM observations
    WHERE observed_at < date_trunc('day', CAST(:observed AS timestamptz), 'UTC')
      AND observed_at >= CAST(:observed AS timestamptz) - interval '30 days'
      AND extract(hour FROM observed_at AT TIME ZONE 'UTC') =
          extract(hour FROM CAST(:observed AS timestamptz) AT TIME ZONE 'UTC')
    ORDER BY CAST(observed_at AT TIME ZONE 'UTC' AS date), observed_at DESC, source DESC, retrieved_at DESC, value
""")


REPORT_ACTIVITY = text("""
    WITH canonical AS (
        SELECT DISTINCT ON (COALESCE(report.incident_id, report.id))
            report.h3_id, report.category, review.reviewed_at
        FROM citizen_reports AS report
        JOIN LATERAL (
            SELECT reviewed_at FROM report_reviews WHERE report_id = report.id AND decision = 'verified'
            ORDER BY reviewed_at LIMIT 1
        ) AS review ON true
        JOIN geo_cells AS cell ON cell.city_id = report.city_id AND cell.h3_id = report.h3_id
        WHERE report.city_id = 'IN-CH' AND report.status = 'submitted' AND report.verification_status = 'verified'
        ORDER BY COALESCE(report.incident_id, report.id), review.reviewed_at, report.id
    ), daily AS (
        SELECT h3_id, category, date_trunc('day', reviewed_at, 'UTC') AS day, count(*) AS value
        FROM canonical
        WHERE reviewed_at >= CAST(:day AS timestamptz) - interval '30 days'
          AND reviewed_at < CAST(:day AS timestamptz) + interval '1 day'
          AND (CAST(:cell AS text) IS NULL OR h3_id=:cell AND category=:category)
        GROUP BY h3_id, category, day
    )
    SELECT h3_id, category, max(value) FILTER (WHERE day = :day) AS latest,
           array_agg(value ORDER BY day) FILTER (WHERE day < :day) AS baseline
    FROM daily GROUP BY h3_id, category
    HAVING count(*) FILTER (WHERE day < :day) >= 12 AND max(value) FILTER (WHERE day = :day) IS NOT NULL
    ORDER BY latest DESC, h3_id, category LIMIT 50
""")


def report_activity(connection, params):
    return connection.execute(REPORT_ACTIVITY, params)


def recent_report_warning(connection, params):
    return connection.execute(text("""
        SELECT EXISTS(SELECT 1 FROM early_warnings WHERE cell_id=:cell AND incident_category=:category
            AND occurred_at >= CAST(:day AS timestamptz) - interval '2 days')
    """), params)


def report_activity_priority(connection, params):
    return connection.execute(text(f"""
        WITH local_scores AS ({PRIORITY_SCORES})
        SELECT count(score) AS scored_groups, max(score) AS peak_priority
        FROM local_scores WHERE category=:category
    """), params)


def insert_report_warning(connection, params):
    return connection.execute(text("""
        INSERT INTO early_warnings
            (id, investigation_id, city_id, cell_id, incident_category, category, occurred_at, expires_at, status, evidence)
        VALUES (:id, :investigation, 'IN-CH', :cell, :category, 'verified_report_anomaly',
                :day, :expires, 'active', CAST(:evidence AS jsonb))
        ON CONFLICT DO NOTHING
    """), params)


def pending_report_events(connection):
    return connection.execute(text("""
        SELECT review.id, report.h3_id, report.category, date_trunc('day', review.reviewed_at, 'UTC') AS day
        FROM report_reviews review JOIN citizen_reports report ON report.id=review.report_id
        WHERE review.decision='verified' AND review.monitor_processed_at IS NULL
            AND report.city_id='IN-CH' AND review.reviewed_at <= now()
        ORDER BY review.monitor_attempted_at NULLS FIRST, review.id
        LIMIT 100 FOR UPDATE OF review SKIP LOCKED
    """))


def mark_events_attempted(connection, params):
    return connection.execute(text("""
        UPDATE report_reviews SET monitor_attempted_at=now() WHERE id=ANY(:ids)
    """), params)


def mark_events_processed(connection, params):
    return connection.execute(text("""
        UPDATE report_reviews SET monitor_processed_at=now(), monitor_warning_id=(
            SELECT id FROM early_warnings WHERE category='verified_report_anomaly'
                AND cell_id=:cell AND incident_category=:category AND occurred_at=:day
        ) WHERE id=ANY(:ids)
    """), params)


def insert_station_observation(connection, params):
    return connection.execute(text("""
        INSERT INTO monitoring_pm25 (station_id, sensor_id, observed_at, retrieved_at, value, averaging_period_minutes)
        VALUES (:station, :sensor, :observed, :retrieved, :value, :period)
        ON CONFLICT DO NOTHING RETURNING station_id
    """), params)


def stored_observation(connection, params):
    return connection.execute(text("""
        SELECT value,averaging_period_minutes FROM monitoring_pm25
        WHERE station_id=:station AND sensor_id=:sensor AND observed_at=:observed
    """), params)


def update_averaging_period(connection, params):
    return connection.execute(text("""
        UPDATE monitoring_pm25 SET averaging_period_minutes=:period
        WHERE station_id=:station AND sensor_id=:sensor AND observed_at=:observed
    """), params)


def station_baseline(connection, params):
    return connection.execute(BASELINE, params)


def recover_station_warnings(connection, params):
    return connection.execute(text("""
        UPDATE early_warnings SET status = 'recovered'
        WHERE station_id = :station AND status = 'active' AND occurred_at < :observed
            AND evidence->>'averaging_period_minutes' IS NOT DISTINCT FROM CAST(:period AS text)
    """), params)


def recent_station_warning(connection, params):
    return connection.execute(text("""
        SELECT EXISTS (SELECT 1 FROM early_warnings
            WHERE station_id = :station AND occurred_at > CAST(:observed AS timestamptz) - interval '6 hours')
    """), params)


def station_day_observations(connection, params):
    return connection.execute(text("""
        SELECT observed_at,value FROM monitoring_pm25
        WHERE station_id=:station AND sensor_id=:sensor AND averaging_period_minutes=15
            AND observed_at > CAST(:observed AS timestamptz) - interval '24 hours'
            AND observed_at <= :observed
        ORDER BY observed_at
    """), params)


def insert_station_warning(connection, params):
    return connection.execute(text("""
        INSERT INTO early_warnings
            (id, investigation_id, city_id, station_id, category, occurred_at, expires_at, status, evidence)
        VALUES (:id, :investigation, 'IN-CH', :station, 'station_pm25_anomaly', :observed,
                :expires, 'active', CAST(:evidence AS jsonb))
        ON CONFLICT DO NOTHING
    """), params)


def expire_active_warnings(connection):
    return connection.execute(text("""
        UPDATE early_warnings SET status='expired' WHERE status='active' AND expires_at <= now()
    """))


def upsert_monitoring_check(connection, params):
    return connection.execute(text("""
        INSERT INTO monitoring_checks (name, status, counts) VALUES (:name, :status, CAST(:counts AS jsonb))
        ON CONFLICT (name) DO UPDATE SET checked_at=excluded.checked_at,
            status=excluded.status, counts=excluded.counts
    """), params)
