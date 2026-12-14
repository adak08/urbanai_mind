"""City profile application logic."""

from sqlalchemy import text
from backend.src.services.ingestion.city_ingestion import CATEGORIES

PUBLIC_SOURCES = text("""SELECT s.source_key,s.category,s.title,s.publisher,s.source_url,s.rights,s.coverage,
    s.observed_on,s.last_checked_at,s.last_status,p.retrieved_at,p.sha256,
    CASE WHEN p.id IS NULL THEN 'unavailable' WHEN s.refresh_days=0 THEN 'historical'
         WHEN greatest(p.retrieved_at, CASE WHEN s.last_status='unchanged' THEN s.last_checked_at END)
              < now()-make_interval(days=>s.refresh_days) THEN 'stale' ELSE 'snapshot' END AS freshness,
    (SELECT count(*) FROM city_profile_records WHERE snapshot_id=p.id) AS records
    FROM city_ingestion_sources s LEFT JOIN city_ingestion_snapshots p ON p.id=s.active_snapshot
    WHERE p.id IS NOT NULL ORDER BY s.category,s.source_key""")


def profile_sources(connection):
    sources = [dict(row) for row in connection.execute(PUBLIC_SOURCES).mappings()]
    return {"city_id": "IN-CH", "sources": sources,
            "unavailable_categories": [category for category in CATEGORIES if all(s["category"] != category for s in sources)]}


def cell_profile(connection, cell_id):
    sources = profile_sources(connection)["sources"]
    counts = connection.execute(text("""SELECT cell.resolution, s.source_key,
            count(r.external_id) FILTER (WHERE r.geom IS NOT NULL) AS spatial_records,
            count(r.external_id) FILTER (WHERE ST_Intersects(cell.geom,r.geom)) AS matching_records
        FROM geo_cells cell LEFT JOIN city_ingestion_sources s ON s.active_snapshot IS NOT NULL
        LEFT JOIN city_profile_records r ON r.snapshot_id=s.active_snapshot
        WHERE cell.city_id='IN-CH' AND cell.h3_id=:cell GROUP BY cell.resolution,s.source_key
    """), {"cell": cell_id}).mappings().all()
    if not counts:
        raise LookupError("This cell is outside the loaded Chandigarh grid.")
    indexed = {row["source_key"]: row for row in counts}
    categories = []
    for category in CATEGORIES:
        category_sources = [source | {"matching_records": indexed[source["source_key"]]["matching_records"],
                                      "spatial_records": indexed[source["source_key"]]["spatial_records"]}
                            for source in sources if source["category"] == category]
        spatial = sum(source["spatial_records"] for source in category_sources)
        matching = sum(source["matching_records"] for source in category_sources)
        status = ("available" if matching else "no_matches" if spatial else
                  "citywide_only" if category_sources else "unavailable")
        categories.append({"category": category, "status": status, "records": matching if spatial else None,
                           "sources": category_sources})
    return {"cell_id": cell_id, "resolution": counts[0]["resolution"], "categories": categories}


def profile_records(connection, category, cell_id=None, *, spatial_only=False, limit=50):
    if cell_id and not connection.execute(text("SELECT 1 FROM geo_cells WHERE city_id='IN-CH' AND h3_id=:cell"),
                                          {"cell": cell_id}).first():
        raise LookupError("This cell is outside the loaded Chandigarh grid.")
    return [dict(row) for row in connection.execute(text("""
        SELECT s.source_key,s.category,s.publisher,s.source_url,s.rights,s.coverage,r.external_id,r.label,
               r.metric,r.value,r.unit,r.status,coalesce(r.observed_on,s.observed_on) AS observed_on,
               r.locator,ST_AsGeoJSON(r.geom,7)::jsonb AS geometry,p.retrieved_at
        FROM city_ingestion_sources s JOIN city_ingestion_snapshots p ON p.id=s.active_snapshot
        JOIN city_profile_records r ON r.snapshot_id=p.id
        WHERE (CAST(:category AS text) IS NULL OR s.category=:category)
          AND (NOT :spatial OR r.geom IS NOT NULL)
          AND (CAST(:cell AS text) IS NULL OR EXISTS(SELECT 1 FROM geo_cells AS cell
            WHERE cell.city_id='IN-CH' AND cell.h3_id=:cell AND ST_Intersects(cell.geom,r.geom)))
        ORDER BY (r.metric IS NULL), s.source_key,r.external_id LIMIT :limit
    """), {"category": category, "cell": cell_id, "spatial": spatial_only, "limit": limit}).mappings()]
