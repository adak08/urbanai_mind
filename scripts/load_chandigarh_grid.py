import json
import os
import subprocess
from pathlib import Path

from sqlalchemy import create_engine, text

from prepare_chandigarh_boundary import boundary_feature


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data/raw/osm/chandigarh-ut-relation-1942809-v41.json"
SOURCE_SHA256 = "724fc274eaf974949d9ce5a36b67a56ad8c4a1042dc49a2099a94efcc750aa44"

UPSERT_BOUNDARY = text("""
    INSERT INTO geo_boundaries (city_id, geom, provenance)
    VALUES (:city_id, ST_Multi(ST_GeomFromGeoJSON(:geometry)), CAST(:provenance AS jsonb))
    ON CONFLICT (city_id) DO UPDATE SET geom = EXCLUDED.geom, provenance = EXCLUDED.provenance
""")

REPLACE_GRID = text("""
    WITH boundary AS (
        SELECT geom FROM geo_boundaries WHERE city_id = :city_id
    ), candidates AS (
        SELECT h3_id, ST_ForcePolygonCCW(ST_GeomFromGeoJSON(full_geom)) AS full_geom
        FROM jsonb_to_recordset(CAST(:candidates AS jsonb)) AS cell(h3_id text, full_geom jsonb)
    ), intersections AS (
        SELECT h3_id, full_geom, NOT ST_Covers(boundary.geom, full_geom) AS is_partial,
               ST_ForcePolygonCCW(ST_Multi(ST_CollectionExtract(
                   ST_Intersection(full_geom, boundary.geom), 3
               ))) AS geom
        FROM candidates CROSS JOIN boundary
    ), incoming AS (
        SELECT * FROM intersections WHERE NOT ST_IsEmpty(geom)
    ), removed AS (
        DELETE FROM geo_cells AS old
        WHERE old.city_id = :city_id AND old.resolution = :resolution
          AND NOT EXISTS (SELECT 1 FROM incoming WHERE incoming.h3_id = old.h3_id)
    )
    INSERT INTO geo_cells (city_id, resolution, h3_id, geom, full_geom, is_partial)
    SELECT :city_id, :resolution, h3_id, geom, full_geom, is_partial FROM incoming
    ON CONFLICT (city_id, resolution, h3_id) DO UPDATE SET geom = EXCLUDED.geom,
        full_geom = EXCLUDED.full_geom, is_partial = EXCLUDED.is_partial
""")

CHECK_GRID = text("""
    WITH coverage AS (
        SELECT COUNT(*) AS count, COUNT(*) FILTER (WHERE is_partial) AS partial_count,
               ST_UnaryUnion(ST_Collect(geom)) AS covered_geom
        FROM geo_cells WHERE city_id = :city_id AND resolution = :resolution
    )
    SELECT count, partial_count,
           ST_Area(ST_CollectionExtract(ST_Difference(geom, covered_geom), 3)::geography) AS missing_m2,
           ST_Area(ST_CollectionExtract(ST_Difference(covered_geom, geom), 3)::geography) AS outside_m2
    FROM coverage JOIN geo_boundaries ON city_id = :city_id
""")


def main() -> None:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL and apply the database migrations before loading the grid.")

    boundary = boundary_feature(SNAPSHOT.read_bytes())
    geometry = json.dumps(boundary["geometry"])
    provenance = boundary["properties"]
    if provenance["source_sha256"] != SOURCE_SHA256:
        raise ValueError("The boundary snapshot does not match the audited source checksum.")
    provenance["validation_status"] = "approximate_osm_pilot"
    provenance["h3_library"] = "h3-js 4.5.0"
    provenance["snapshot_retrieved_date"] = "2026-12-09"
    provenance["scope_note"] = "Approximate OpenStreetMap pilot boundary. Edge cells can differ from the government reference."

    result = subprocess.run(
        ["node", str(ROOT / "scripts/h3_candidates.cjs")],
        input=geometry,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"H3 candidate generation failed. Run npm ci in scripts/.\n{result.stderr}")
    candidates = json.loads(result.stdout)

    engine = create_engine(database_url)
    summaries = []
    with engine.begin() as connection:
        connection.execute(UPSERT_BOUNDARY, {
            "city_id": boundary["id"], "geometry": geometry, "provenance": json.dumps(provenance),
        })
        # The boundary upsert holds the city row lock until both resolutions commit.
        for resolution in (8, 9):
            params = {"city_id": boundary["id"], "resolution": resolution}
            connection.execute(REPLACE_GRID, params | {"candidates": json.dumps(candidates[str(resolution)])})
            count, partial, missing_m2, outside_m2 = connection.execute(CHECK_GRID, params).one()
            if not count or missing_m2 >= 1 or outside_m2 >= 1:
                raise RuntimeError(f"Grid coverage failed at H3 resolution {resolution}.")
            summaries.append((resolution, count, partial, missing_m2, outside_m2))

    for resolution, count, partial, missing_m2, outside_m2 in summaries:
        print(f"H3 resolution {resolution}: {count} cells ({partial} clipped), "
              f"{missing_m2:.6f} m² uncovered, {outside_m2:.6f} m² outside the pilot boundary.")


if __name__ == "__main__":
    main()
