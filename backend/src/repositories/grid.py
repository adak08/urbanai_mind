"""Grid application logic."""

from sqlalchemy import text

PILOT_GRID = text("""
    SELECT jsonb_build_object(
        'type', 'FeatureCollection',
        'bbox', jsonb_build_array(ST_XMin(boundary.geom), ST_YMin(boundary.geom),
                                 ST_XMax(boundary.geom), ST_YMax(boundary.geom)),
        'boundary', jsonb_build_object('type', 'Feature', 'properties', '{}'::jsonb,
                                      'geometry', ST_AsGeoJSON(boundary.geom, 15, 0)::jsonb),
        'provenance', boundary.provenance,
        'features', grid.features
    ) AS payload
    FROM geo_boundaries AS boundary
    CROSS JOIN LATERAL (
        SELECT jsonb_agg(jsonb_build_object(
            'type', 'Feature',
            'id', cell.h3_id,
            'geometry', ST_AsGeoJSON(cell.geom, 15, 0)::jsonb,
            'properties', jsonb_build_object('h3_id', cell.h3_id,
                'resolution', cell.resolution, 'is_partial', cell.is_partial)
        ) ORDER BY cell.h3_id) AS features
        FROM geo_cells AS cell
        WHERE cell.city_id = boundary.city_id AND cell.resolution = :resolution
    ) AS grid
    WHERE boundary.city_id = :city_id AND grid.features IS NOT NULL
""")


def station_rows(engine):
    with engine.connect() as connection:
        return connection.execute(text("""
                    WITH stations AS (
                        SELECT DISTINCT ON (s.location_id) s.location_id,s.sensor_id,s.station_name,s.geom,s.archive_url,
                               r.observed_at,r.concentration_ug_m3 FROM pm25_samples s
                        JOIN pm25_readings r ON s.sha256=r.sample_sha256 WHERE s.city_id='IN-CH'
                        ORDER BY s.location_id,r.observed_at DESC,s.retrieved_at DESC,s.sha256
                    )
                    SELECT s.*,ST_X(geom) AS lon,ST_Y(geom) AS lat,w.id AS alert_id, fresh.observed_at AS newer_at,
                           fresh.value AS newer_value FROM stations s
                    LEFT JOIN LATERAL (SELECT observed_at,value FROM monitoring_pm25
                        WHERE station_id=s.location_id AND sensor_id=s.sensor_id AND observed_at>s.observed_at
                        ORDER BY observed_at DESC LIMIT 1) fresh ON true
                    LEFT JOIN LATERAL (SELECT id FROM early_warnings WHERE city_id='IN-CH' AND station_id=s.location_id
                        AND category='station_pm25_anomaly' AND status='active' AND expires_at>now()
                        ORDER BY occurred_at DESC LIMIT 1) w ON true ORDER BY s.location_id
                """)).mappings().all()


def facility_geojson(engine):
    with engine.connect() as connection:
        return connection.execute(text("""
                    WITH snapshot AS (
                        SELECT * FROM facility_snapshots WHERE city_id='IN-CH'
                        ORDER BY source_at DESC, retrieved_at DESC, sha256 LIMIT 1
                    )
                    SELECT jsonb_build_object('type','FeatureCollection','source_at',s.source_at,
                        'source_url',s.source_url,'retrieved_at',s.retrieved_at,'features',
                        COALESCE((SELECT jsonb_agg(jsonb_build_object('type','Feature','id',f.osm_type||'/'||f.osm_id,
                          'geometry',ST_AsGeoJSON(f.point)::jsonb,'properties',jsonb_build_object(
                          'name',f.name,'category',f.category)) ORDER BY f.osm_type,f.osm_id)
                          FROM critical_facilities f WHERE f.snapshot_sha256=s.sha256),'[]'::jsonb))
                    FROM snapshot s
                """)).scalar_one_or_none()


def pilot_grid(engine, city_id, resolution):
    with engine.connect() as connection:
        return connection.execute(
                    PILOT_GRID, {"city_id": city_id, "resolution": resolution}
                ).scalar_one_or_none()
