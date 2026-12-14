"""Reports application logic."""

from sqlalchemy import text
from backend.src.repositories.inspection_priority import PRIORITY_SCORES
from backend.src.repositories.inspection_priority import PRIORITY_QUEUE
from backend.src.repositories.incidents import INCIDENT_HISTORY

LOCATION_FIELD = """
    CASE WHEN geom IS NOT NULL THEN jsonb_build_object(
        'latitude', ST_Y(geom), 'longitude', ST_X(geom), 'source', location_source
    ) END AS location
"""


REPORT_FIELDS = f"""
    id, city_id, description, category, submitted_at, observed_at, h3_id,
    status, verification_status, privacy_status, location_accuracy_m, {LOCATION_FIELD},
    EXISTS (SELECT 1 FROM report_photos WHERE report_id = citizen_reports.id) AS has_photo,
    (SELECT reason FROM report_reviews WHERE report_id = citizen_reports.id ORDER BY id DESC LIMIT 1) AS review_reason
"""


MAINTENANCE_TRACKING = """
    (SELECT jsonb_build_object('status', task.status, 'version', task.version,
        'updated_at', task.updated_at, 'feedback', (
            SELECT jsonb_build_object('closure_version', feedback.closure_version, 'outcome', feedback.outcome,
                                      'decision', feedback.decision, 'submitted_at', feedback.submitted_at)
            FROM maintenance_feedback AS feedback
            WHERE feedback.report_id = citizen_reports.id AND feedback.task_id = task.id
            ORDER BY feedback.closure_version DESC LIMIT 1
        )) FROM maintenance_tasks AS task WHERE task.incident_id = citizen_reports.incident_id
          AND citizen_reports.status = 'submitted' AND citizen_reports.verification_status = 'verified'
    ) AS maintenance
"""


GET_REPORT = text(f"""
    SELECT {REPORT_FIELDS}, {MAINTENANCE_TRACKING} FROM citizen_reports
    WHERE id = :id AND (:official OR user_id = :account_id)
""")


LIST_REPORTS = text(f"""
    SELECT {REPORT_FIELDS}, {MAINTENANCE_TRACKING} FROM citizen_reports
    WHERE :official OR user_id = :account_id
    ORDER BY submitted_at DESC, id DESC LIMIT :limit OFFSET :offset
""")


NEARBY_RADIUS_M = 20


NEARBY_LIMIT = 10


GET_INCIDENT_REPORT = text(f"""
    SELECT {REPORT_FIELDS}, incident_id, incident_version FROM citizen_reports WHERE id = :id
""")


NEARBY_REPORTS = text(f"""
    SELECT {REPORT_FIELDS}, incident_id, incident_version, matches.distance_m
    FROM citizen_reports
    JOIN (
        SELECT nearby.id AS candidate_id,
               ST_Distance(CAST(nearby.geom AS geography), CAST(source.geom AS geography)) AS distance_m
        FROM citizen_reports AS source
        JOIN citizen_reports AS nearby ON nearby.city_id = source.city_id
            AND nearby.category = source.category AND nearby.id <> source.id
        WHERE source.id = :id AND source.geom IS NOT NULL
            AND source.status = 'submitted' AND source.verification_status <> 'rejected'
            AND nearby.geom IS NOT NULL AND nearby.category <> 'other'
            AND nearby.status = 'submitted' AND nearby.verification_status <> 'rejected'
            AND ST_DWithin(CAST(nearby.geom AS geography), CAST(source.geom AS geography), :radius_m)
        ORDER BY distance_m, nearby.id
        LIMIT :limit
    ) AS matches ON matches.candidate_id = citizen_reports.id
    ORDER BY matches.distance_m, citizen_reports.id
""")


REPORT_CELL_COUNTS = text(f"""
    WITH priorities AS ({PRIORITY_SCORES}), detail_cells AS (
        SELECT h3_id FROM geo_cells WHERE city_id = :city_id AND resolution = 9
    ), per_cell AS (
        SELECT report.h3_id, cell.h3_id AS mapped_h3_id, count(*) AS total,
               count(*) FILTER (WHERE verification_status = 'unverified') AS unverified,
               count(*) FILTER (WHERE verification_status = 'needs_information') AS needs_information,
               count(*) FILTER (WHERE verification_status = 'verified') AS verified,
               count(*) FILTER (WHERE verification_status = 'rejected') AS rejected,
               max(p.score) FILTER (WHERE report.verification_status='verified' AND report.status='submitted') AS peak_priority
        FROM citizen_reports AS report LEFT JOIN detail_cells AS cell ON cell.h3_id = report.h3_id
        LEFT JOIN priorities p ON COALESCE(p.incident_id,p.report_id)=COALESCE(report.incident_id,report.id)
        WHERE report.city_id = :city_id
        GROUP BY report.h3_id, cell.h3_id
    )
    SELECT jsonb_build_object(
        'city_id', CAST(:city_id AS text),
        'resolution', 9,
        'mapped_reports', coalesce(sum(total) FILTER (WHERE mapped_h3_id IS NOT NULL), 0),
        'reports_without_pins', coalesce(sum(total) FILTER (WHERE h3_id IS NULL), 0),
        'reports_outside_current_grid', coalesce(sum(total) FILTER (WHERE h3_id IS NOT NULL AND mapped_h3_id IS NULL), 0),
        'cells', coalesce(jsonb_agg(jsonb_build_object(
            'h3_id', mapped_h3_id, 'total', total, 'unverified', unverified,
            'needs_information', needs_information, 'verified', verified, 'rejected', rejected, 'peak_priority', peak_priority
        ) ORDER BY mapped_h3_id) FILTER (WHERE mapped_h3_id IS NOT NULL), '[]'::jsonb)
    )
    FROM per_cell
    HAVING EXISTS (SELECT 1 FROM detail_cells)
""")


FIND_REPLAY = text(f"""
    SELECT request_sha256, {REPORT_FIELDS} FROM citizen_reports
    WHERE user_id = :account_id AND idempotency_key = :idempotency_key
""")


LOCATE_REPORT = text("""
    WITH point AS (
        SELECT ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326) AS geom
    )
    SELECT ST_Covers(boundary.geom, point.geom) AS covered, cell.h3_id
    FROM geo_boundaries AS boundary CROSS JOIN point
    LEFT JOIN LATERAL (
        SELECT h3_id FROM geo_cells
        WHERE city_id = boundary.city_id AND resolution = 9 AND ST_Covers(geom, point.geom)
        ORDER BY h3_id LIMIT 1
    ) AS cell ON true
    WHERE boundary.city_id = 'IN-CH'
""")


INSERT_REPORT = text(f"""
    INSERT INTO citizen_reports (
        id, user_id, city_id, description, category, observed_at, geom, h3_id,
        location_source, location_accuracy_m, idempotency_key, request_sha256
    )
    VALUES (
        :id, :account_id, 'IN-CH', :description, :category, :observed_at,
        ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326), :h3_id,
        :location_source, :location_accuracy_m, :idempotency_key, :request_sha256
    )
    RETURNING {REPORT_FIELDS}
""")


def lock_report_account(connection, account_id):
    connection.execute(text("""
        SELECT id FROM report_accounts WHERE id = :account_id FOR UPDATE
    """), {"account_id": account_id}).scalar_one()


def recent_report_count(connection, account_id):
    return connection.execute(text("""
        SELECT count(*) FROM citizen_reports
        WHERE user_id = :account_id AND submitted_at >= now() - interval '10 minutes'
    """), {"account_id": account_id}).scalar_one()


def list_reports(connection, params):
    return connection.execute(LIST_REPORTS, params)


def pilot_cell_exists(connection, params):
    return connection.execute(text("SELECT 1 FROM geo_cells WHERE city_id=:city AND h3_id=:cell"), params)


def inspection_queue(connection, params):
    return connection.execute(PRIORITY_QUEUE, params)


def report_cell_counts(connection, params):
    return connection.execute(REPORT_CELL_COUNTS, params)


def report_by_id(connection, params):
    return connection.execute(GET_REPORT, params)


def incident_report(connection, params):
    return connection.execute(GET_INCIDENT_REPORT, params)


def nearby_reports(connection, params):
    return connection.execute(NEARBY_REPORTS, params)


def incident_history(connection, params):
    return connection.execute(INCIDENT_HISTORY, params)


def report_photo(connection, params):
    return connection.execute(text("""
        SELECT photo.content, photo.sha256, photo.cloudinary_cloud_name, photo.cloudinary_public_id
        FROM report_photos AS photo
        JOIN citizen_reports AS report ON report.id = photo.report_id
        WHERE report.id = :report_id AND (:official OR report.user_id = :account_id)
    """), params)


def lock_review_status(connection, params):
    return connection.execute(text("""
        SELECT verification_status FROM citizen_reports WHERE id = :report_id FOR UPDATE
    """), params)


def update_review_status(connection, params):
    return connection.execute(text("""
        UPDATE citizen_reports SET verification_status = :decision WHERE id = :report_id
    """), params)


def record_review(connection, params):
    return connection.execute(text("""
        INSERT INTO report_reviews (report_id, official_id, previous_status, decision, reason)
        VALUES (:report_id, :official_id, :previous, :decision, :reason)
    """), params)


def report_replay(connection, params):
    return connection.execute(FIND_REPLAY, params)


def locate_report(connection, params):
    return connection.execute(LOCATE_REPORT, params)


def insert_report(connection, params):
    return connection.execute(INSERT_REPORT, params)


def insert_report_photo(connection, params):
    return connection.execute(text("""
        INSERT INTO report_photos (report_id, content, sha256, cloudinary_cloud_name, cloudinary_public_id)
        VALUES (:report_id, :content, :sha256, :cloud_name, :public_id)
    """), params)
