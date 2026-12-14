"""Inspection priority application logic."""

from sqlalchemy import bindparam, text

PRIORITY_SCORES = """
    WITH members AS (
        SELECT report.id AS report_id, report.incident_id, report.category, evidence.severity,
               evidence.reason, evidence.reviewed_at, evidence.official_id,
               COALESCE(evidence.facility_status, 'unknown') AS facility_status,
               evidence.facility_name, evidence.facility_source,
               ST_Distance(CAST(report.geom AS geography), CAST(evidence.facility_geom AS geography))
                   AS facility_distance_m,
               min(report.submitted_at) OVER incident_members AS first_reported_at,
               row_number() OVER (
                   incident_members
                   ORDER BY CASE evidence.severity WHEN 'high' THEN 3 WHEN 'moderate' THEN 2 WHEN 'low' THEN 1 ELSE 0 END DESC,
                            evidence.id DESC NULLS LAST, report.id
               ) AS evidence_rank
        FROM citizen_reports AS report
        LEFT JOIN maintenance_tasks AS maintenance ON maintenance.incident_id = report.incident_id
        LEFT JOIN LATERAL (
            SELECT * FROM inspection_reviews
            WHERE report_id = report.id
            ORDER BY id DESC LIMIT 1
        ) evidence ON TRUE
        WHERE report.city_id = :city_id AND report.geom IS NOT NULL AND report.category <> 'other'
          AND report.status = 'submitted' AND report.verification_status = 'verified'
          AND COALESCE(maintenance.status, 'reopened') <> 'closed'
          AND (CAST(:cell_id AS text) IS NULL OR EXISTS (
              SELECT 1 FROM geo_cells AS scope WHERE scope.city_id = report.city_id
                AND scope.h3_id = :cell_id AND ST_Covers(scope.geom, report.geom)
          ))
        WINDOW incident_members AS (PARTITION BY report.incident_id, CASE WHEN report.incident_id IS NULL THEN report.id END)
    ), factors AS (
        SELECT *, GREATEST(0, EXTRACT(EPOCH FROM (now() - first_reported_at)) / 86400) AS unresolved_days,
               CASE severity WHEN 'low' THEN 1.0 / 3 WHEN 'moderate' THEN 2.0 / 3 WHEN 'high' THEN 1.0 END AS severity_factor,
               CASE facility_status
                   WHEN 'identified' THEN 1.0 - LEAST(1.0, facility_distance_m / 500)
                   WHEN 'none_within_500m' THEN 0.0
               END AS facility_factor
        FROM members WHERE evidence_rank = 1
    )
    SELECT incident_id, report_id, category, first_reported_at, unresolved_days,
           severity, reason, reviewed_at, official_id, facility_status, facility_name,
           facility_source, facility_distance_m,
           CAST(60 * severity_factor AS double precision) AS severity_points,
           CAST(25 * facility_factor AS double precision) AS facility_points,
           CAST(15 * LEAST(unresolved_days / 30, 1) AS double precision) AS duration_points,
           CAST(round(CAST(60 * severity_factor + 25 * facility_factor +
                           15 * LEAST(unresolved_days / 30, 1) AS numeric), 2) AS double precision) AS score
    FROM factors
"""


PRIORITY_QUEUE = text(PRIORITY_SCORES + """
    WHERE CAST(:category AS text) IS NULL OR category=:category
    ORDER BY score DESC NULLS LAST, first_reported_at, report_id
    LIMIT :limit OFFSET :offset
""").bindparams(bindparam("cell_id", value=None), bindparam("category", value=None))


def lock_priority_request(connection, params):
    return connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), params)


def inspection_replay(connection, params):
    return connection.execute(text("""
        SELECT report_id, official_id, request_sha256 FROM inspection_reviews WHERE request_id = :request_id
    """), params)


def lock_inspection_report(connection, params):
    return connection.execute(text("""
        SELECT category, incident_id, verification_status, status, geom IS NOT NULL AS has_pin
        FROM citizen_reports WHERE id = :report_id FOR UPDATE
    """), params)


def close_enough_for_review(connection, params):
    return connection.execute(text("""
        SELECT ST_DWithin(CAST(geom AS geography),
            CAST(ST_SetSRID(ST_MakePoint(:facility_longitude, :facility_latitude), 4326) AS geography), 500)
        FROM citizen_reports WHERE id = :report_id
    """), params)


def record_inspection_review(connection, params):
    return connection.execute(text("""
        INSERT INTO inspection_reviews (
            request_id, request_sha256, report_id, official_id, incident_id, severity, reason,
            facility_status, facility_name, facility_geom, facility_source
        ) VALUES (
            :request_id, :digest, :report_id, :official_id, :incident_id, :severity, :reason,
            :facility_status, :facility_name,
            ST_SetSRID(ST_MakePoint(CAST(:facility_longitude AS float8), CAST(:facility_latitude AS float8)), 4326),
            :facility_source
        )
    """), params)
