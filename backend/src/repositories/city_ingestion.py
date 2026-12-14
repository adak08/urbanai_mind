"""City ingestion application logic."""

from sqlalchemy import text

INSERT_RECORD = text("""WITH incoming AS (
        SELECT ST_SetSRID(ST_GeomFromGeoJSON(CAST(:geometry AS text)),4326) AS geom
    ), checked AS (
        SELECT CASE WHEN :clip AND ST_Dimension(incoming.geom)=1
               THEN ST_CollectionExtract(ST_Intersection(incoming.geom, boundary.geom),2) ELSE incoming.geom END AS geom,
               boundary.geom AS boundary
        FROM incoming LEFT JOIN geo_boundaries AS boundary ON boundary.city_id='IN-CH'
    ) INSERT INTO city_profile_records(snapshot_id,external_id,label,metric,value,unit,status,observed_on,locator,geom)
      SELECT :snapshot,:external_id,:label,:metric,:value,:unit,:status,:observed_on,:locator,geom FROM checked
      WHERE geom IS NULL OR (NOT ST_IsEmpty(geom) AND ST_IsValid(geom) AND ST_CoveredBy(geom,boundary))""")


def use_repeatable_read(connection):
    return connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))


def list_sources(connection):
    return connection.execute(text("""SELECT source_key,category,title,publisher,source_url,rights,coverage,
    observed_on,refresh_days,adapter,last_checked_at,last_status,active_snapshot
    FROM city_ingestion_sources ORDER BY source_key"""))


def list_snapshots(connection, params):
    return connection.execute(text("""SELECT id,sha256,format,options,retrieved_at,reviewed_at,review_note,mapping
    FROM city_ingestion_snapshots WHERE source_key=:source ORDER BY retrieved_at DESC LIMIT 30"""), params)


def source_adapter(connection, params):
    return connection.execute(text("SELECT adapter FROM city_ingestion_sources WHERE source_key=:source"), params)


def snapshot_payload(connection, params):
    return connection.execute(text("""SELECT s.adapter,s.category,p.raw FROM city_ingestion_snapshots p
    JOIN city_ingestion_sources s USING(source_key) WHERE p.id=:id"""), params)


def snapshot_source(connection, params):
    return connection.execute(text("SELECT source_key FROM city_ingestion_snapshots WHERE id=:id"), params)


def lock_source(connection, params):
    return connection.execute(text("SELECT 1 FROM city_ingestion_sources WHERE source_key=:source FOR UPDATE"), params)


def reject_snapshot(connection, params):
    return connection.execute(text("""UPDATE city_ingestion_snapshots SET reviewed_at=now(),
    reviewed_by=:actor,review_note=:note WHERE id=:id AND reviewed_at IS NULL"""), params)


def mark_source_rejected(connection, params):
    return connection.execute(text("""UPDATE city_ingestion_sources SET last_status='rejected' WHERE source_key=:source
    AND :id=(SELECT id FROM city_ingestion_snapshots WHERE source_key=:source ORDER BY retrieved_at DESC LIMIT 1)"""), params)


def insert_source(connection, params):
    return connection.execute(text("""INSERT INTO city_ingestion_sources
    (source_key, category, title, publisher, source_url, rights, coverage, observed_on, refresh_days, adapter, registered_by)
    VALUES (:source_key,:category,:title,:publisher,:source_url,:rights,:coverage,:observed_on,:refresh_days,:adapter,:actor)
    ON CONFLICT(source_key) DO NOTHING"""), params)


def registered_source(connection, params):
    return connection.execute(text("SELECT * FROM city_ingestion_sources WHERE source_key=:source_key"), params)


def upsert_snapshot(connection, params):
    return connection.execute(text("""INSERT INTO city_ingestion_snapshots AS snapshot
    (id,source_key,sha256,raw,format,options) VALUES (:id,:source,:sha,:raw,:format,CAST(:options AS jsonb))
    ON CONFLICT(source_key,sha256,format,options) DO UPDATE SET sha256=EXCLUDED.sha256 RETURNING snapshot.id"""), params)


def record_staging_check(connection, params):
    return connection.execute(text("""UPDATE city_ingestion_sources AS source SET last_checked_at=now(),
    last_status=CASE WHEN source.active_snapshot = snapshot.id THEN 'unchanged'
                     WHEN snapshot.reviewed_at IS NULL THEN 'awaiting_review'
                     WHEN snapshot.mapping IS NULL THEN 'rejected' ELSE 'superseded' END
    FROM city_ingestion_snapshots AS snapshot WHERE source.source_key=:source AND snapshot.id=:id"""), params)


def lock_active_snapshot(connection, params):
    return connection.execute(text("SELECT active_snapshot FROM city_ingestion_sources WHERE source_key=:source FOR UPDATE"), params)


def stored_snapshot(connection, params):
    return connection.execute(text("SELECT * FROM city_ingestion_snapshots WHERE id=:id"), params)


def snapshot_retrieved_at(connection, params):
    return connection.execute(text("SELECT retrieved_at FROM city_ingestion_snapshots WHERE id=:id"), params)


def insert_snapshot_records(connection, params):
    return connection.execute(INSERT_RECORD, params)


def publish_snapshot(connection, params):
    return connection.execute(text("""UPDATE city_ingestion_snapshots SET reviewed_at=now(), reviewed_by=:actor,
    review_note=:note,mapping=CAST(:mapping AS jsonb) WHERE id=:id"""), params)


def set_active_snapshot(connection, params):
    return connection.execute(text("UPDATE city_ingestion_sources SET active_snapshot=:id,last_status='published' WHERE source_key=:source"), params)


def snapshot_for_preview(connection, params):
    return connection.execute(text("""SELECT p.raw,p.format,p.options,s.category,s.adapter
    FROM city_ingestion_snapshots p JOIN city_ingestion_sources s USING(source_key) WHERE p.id=:id"""), params)


def due_refresh_sources(connection, params):
    return connection.execute(text("""SELECT source_key, category FROM city_ingestion_sources
    WHERE adapter='osm-infrastructure' AND refresh_days>0
      AND (CAST(:source AS text) IS NULL OR source_key=:source)
      AND (last_checked_at IS NULL OR last_checked_at < now()-make_interval(days=>CASE
           WHEN last_status='failed' THEN 1 ELSE refresh_days END))
    ORDER BY source_key FOR UPDATE SKIP LOCKED"""), params)


def mark_source_checking(connection, params):
    return connection.execute(text("UPDATE city_ingestion_sources SET last_checked_at=now(),last_status='checking' WHERE source_key=:source_key"), params)


def comparable_snapshot(connection, params):
    return connection.execute(text("""SELECT p.raw,p.id=s.active_snapshot AS active,p.reviewed_at
        FROM city_ingestion_sources s JOIN city_ingestion_snapshots p USING(source_key)
        WHERE s.source_key=:source_key ORDER BY p.retrieved_at DESC LIMIT 1
    """), params)


def update_source_status(connection, params):
    return connection.execute(text("""UPDATE city_ingestion_sources SET last_status=:state
    WHERE source_key=:source_key"""), params)


def mark_source_failed(connection, params):
    return connection.execute(text("UPDATE city_ingestion_sources SET last_status='failed' WHERE source_key=:source_key"), params)
