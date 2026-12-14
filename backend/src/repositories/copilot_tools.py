"""Copilot tools application logic."""

from sqlalchemy import Engine, text
from backend.src.repositories.inspection_priority import PRIORITY_SCORES

CELLS = text("""
    SELECT cell.h3_id, cell.resolution, cell.is_partial,
           boundary.provenance->>'snapshot_retrieved_date' AS snapshot_date,
           round((ST_Area(cell.geom::geography) / 1000000)::numeric, 3) AS area_km2
    FROM geo_cells AS anchor
    JOIN geo_cells AS cell ON cell.city_id = anchor.city_id AND cell.resolution = anchor.resolution
        AND (cell.h3_id = anchor.h3_id OR (:neighbours AND ST_DWithin(cell.full_geom, anchor.full_geom, 1e-9)))
    JOIN geo_boundaries AS boundary ON boundary.city_id = cell.city_id
    WHERE anchor.city_id = :city_id AND anchor.h3_id = :cell_id
    ORDER BY cell.h3_id
    LIMIT 7
""")


OWN_REPORTS = text("""
    SELECT id, category, verification_status, submitted_at
    FROM citizen_reports WHERE city_id = :city_id AND user_id = :account_id
    ORDER BY submitted_at DESC, id DESC LIMIT 5
""")


INCIDENT_CONDITIONS = """
WHERE report.city_id = :city_id AND report.status = 'submitted' AND report.verification_status = :review
            AND (CAST(:category AS text) IS NULL OR report.category = :category)
            AND (CAST(:submitted_from AS timestamptz) IS NULL OR report.submitted_at >= :submitted_from)
            AND (CAST(:submitted_before AS timestamptz) IS NULL OR report.submitted_at < :submitted_before)
            AND (CAST(:maintenance AS text) IS NULL OR
                 (:maintenance = 'unresolved' AND COALESCE(task.status, 'reopened') <> 'closed') OR
                 (:maintenance = 'closed' AND task.status = 'closed'))
"""


# Score canonical groups before restricting submissions by geography or time.
SCORED_REPORTS = f"""
    WITH priorities AS ({PRIORITY_SCORES}), matches AS (
        SELECT report.id, report.h3_id, report.geom, report.submitted_at,
               COALESCE(report.incident_id, report.id) AS group_id,
               priority.score, priority.category AS ranked_category, priority.severity,
               priority.unresolved_days, priority.facility_status, priority.facility_distance_m,
               priority.severity_points, priority.facility_points, priority.duration_points, priority.reviewed_at
        FROM citizen_reports report
        LEFT JOIN maintenance_tasks task ON task.incident_id=report.incident_id
        LEFT JOIN priorities priority ON COALESCE(priority.incident_id,priority.report_id)=COALESCE(report.incident_id,report.id)
        {INCIDENT_CONDITIONS}
          AND (CAST(:min_priority AS float8) IS NULL OR priority.score >= :min_priority)
    )
"""


INCIDENT_SCOPES = """
    , scopes AS (
        SELECT cell_id, position FROM unnest(CAST(:cell_ids AS text[])) WITH ORDINALITY AS lookup(cell_id, position)
    ), scoped AS (
        SELECT scope.cell_id, scope.position, m.*
        FROM scopes scope LEFT JOIN geo_cells cell ON cell.city_id=:city_id AND cell.h3_id=scope.cell_id
        LEFT JOIN matches m ON scope.cell_id IS NULL OR CASE WHEN CAST(:radius_m AS integer) IS NULL
            THEN ST_Covers(cell.geom,m.geom)
            ELSE ST_DWithin(ST_PointOnSurface(cell.geom)::geography,m.geom::geography,:radius_m) END
    )
"""


INCIDENT_COUNTS = text(SCORED_REPORTS + INCIDENT_SCOPES + """
    SELECT cell_id,count(id) AS reports,count(DISTINCT group_id) AS groups,
           max(submitted_at) AS latest_submission, max(score) AS peak_priority
    FROM scoped GROUP BY position,cell_id ORDER BY position
""")


FILTERED_PRIORITY = text(SCORED_REPORTS + INCIDENT_SCOPES + """
    SELECT DISTINCT group_id, ranked_category AS category, score, severity, unresolved_days, facility_status,
           facility_distance_m, severity_points, facility_points, duration_points, reviewed_at
    FROM scoped WHERE ranked_category IS NOT NULL
    ORDER BY score DESC NULLS LAST, unresolved_days DESC, group_id LIMIT 5
""")


HOTSPOT_COUNTS = text(SCORED_REPORTS + """
    SELECT cell.h3_id AS cell_id, count(*) AS reports,count(DISTINCT m.group_id) AS groups,
           max(m.submitted_at) AS latest_submission,max(m.score) AS peak_priority
    FROM matches m JOIN geo_cells cell ON cell.city_id=:city_id AND cell.h3_id=m.h3_id AND cell.resolution=9
    GROUP BY cell.h3_id ORDER BY groups DESC, reports DESC, cell.h3_id LIMIT 5
""")


NEARBY_FACILITIES = text("""
    WITH site AS (
        SELECT ST_PointOnSurface(geom)::geography AS point FROM geo_cells
        WHERE city_id = :city_id AND h3_id = :cell_id
    ), snapshot AS (
        SELECT sha256, source_at, retrieved_at, source_url FROM facility_snapshots
        WHERE city_id = :city_id ORDER BY source_at DESC, retrieved_at DESC, sha256 LIMIT 1
    )
    SELECT snapshot.source_at, snapshot.retrieved_at, snapshot.source_url, nearby.*
    FROM site CROSS JOIN snapshot
    LEFT JOIN LATERAL (
        SELECT feature.osm_type, feature.osm_id, feature.category, feature.name,
               ST_Distance(feature.point, site.point) AS distance_m
        FROM critical_facilities AS feature
        WHERE feature.snapshot_sha256 = snapshot.sha256
            AND (CAST(:facility_category AS text) IS NULL OR feature.category = :facility_category)
            AND ST_DWithin(feature.point, site.point, :radius_m)
        ORDER BY distance_m, feature.osm_type, feature.osm_id LIMIT 10
    ) AS nearby ON true
""")


SIDEWALK_LABELS = text("""
    WITH snapshot AS (
        SELECT sha256, retrieved_at FROM sidewalk_samples WHERE city_id = :city_id
        ORDER BY retrieved_at DESC, sha256 DESC LIMIT 1
    )
    SELECT snapshot.retrieved_at, count(labels.label_id) AS total,
           count(*) FILTER (WHERE labels.label_type = 'CurbRamp') AS curb_ramps,
           count(*) FILTER (WHERE labels.label_type = 'NoCurbRamp') AS missing_ramps,
           count(*) FILTER (WHERE labels.label_type = 'SurfaceProblem') AS surface_problems,
           count(*) FILTER (WHERE labels.label_type = 'Obstacle') AS obstacles,
           count(*) FILTER (WHERE labels.label_type = 'NoSidewalk') AS missing_footpaths,
           min(labels.image_capture_month) AS first_imagery, max(labels.image_capture_month) AS last_imagery
    FROM snapshot LEFT JOIN sidewalk_labels AS labels ON labels.sample_sha256 = snapshot.sha256
        AND (CAST(:cell_id AS text) IS NULL OR EXISTS (
            SELECT 1 FROM geo_cells AS cell WHERE cell.city_id = :city_id AND cell.h3_id = :cell_id
                 AND ST_Covers(cell.geom, labels.geom)
        ))
    GROUP BY snapshot.retrieved_at
""")


FACILITY_INVENTORY = text("""
    WITH snapshot AS (
        SELECT sha256, source_at, retrieved_at FROM facility_snapshots WHERE city_id = :city_id
        ORDER BY source_at DESC, retrieved_at DESC, sha256 LIMIT 1
    )
    SELECT source_at, retrieved_at, category, count(*) AS total
    FROM snapshot JOIN critical_facilities ON snapshot.sha256 = critical_facilities.snapshot_sha256
    GROUP BY source_at, retrieved_at, category ORDER BY category
""")


PM25_ARCHIVE = text("""
    WITH readings AS (
        SELECT DISTINCT ON (s.location_id,s.sensor_id,r.observed_at)
            s.location_id,s.sensor_id,s.station_name,s.archive_url,s.retrieved_at,r.observed_at,r.concentration_ug_m3
        FROM pm25_samples s JOIN pm25_readings r ON r.sample_sha256=s.sha256 WHERE s.city_id=:city_id
        ORDER BY s.location_id,s.sensor_id,r.observed_at,s.retrieved_at DESC,s.sha256
    )
    SELECT DISTINCT ON (location_id,sensor_id) *,
           min(observed_at) OVER station AS first_at, count(*) OVER station AS readings
    FROM readings WINDOW station AS (PARTITION BY location_id,sensor_id)
    ORDER BY location_id,sensor_id,observed_at DESC
""")


def read_rows(engine: Engine, statement, **params):
    with engine.connect() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
        return connection.execute(statement, params).mappings().all()
