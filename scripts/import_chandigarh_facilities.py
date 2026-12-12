"""Load a reviewed OpenStreetMap facility snapshot into the Chandigarh pilot."""

import argparse
import json
import os
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from sqlalchemy import create_engine, text


FACILITIES = {"hospital", "clinic", "school"}


def load_snapshot(path: Path, checksum: str):
    if path.stat().st_size > 5_000_000:
        raise ValueError("Facility snapshot exceeds 5 MB.")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != checksum:
        raise ValueError("Facility snapshot checksum mismatch.")
    payload = json.loads(raw)
    if payload.get("error") or payload.get("remark") or not 0 < len(payload.get("elements", [])) <= 4000:
        raise ValueError("Facility response is missing, partial, or too large.")
    source_at = datetime.fromisoformat(payload["osm3s"]["timestamp_osm_base"])
    if source_at.tzinfo is None or source_at > datetime.now(UTC):
        raise ValueError("Invalid OpenStreetMap snapshot timestamp.")
    records = {}
    for item in payload["elements"]:
        tags = item["tags"]
        category = tags.get("amenity") if tags.get("amenity") in FACILITIES else tags.get("healthcare")
        if category not in FACILITIES:
            continue
        osm_type, osm_id = item["type"], item["id"]
        point = item if osm_type == "node" else item["center"]
        lat, lon = point["lat"], point["lon"]
        if osm_type not in {"node", "way", "relation"} or type(osm_id) is not int or osm_id <= 0:
            raise ValueError("Invalid OpenStreetMap feature ID.")
        if not (30 <= lat <= 31 and 76 <= lon <= 78):
            raise ValueError("Feature is outside the permissible geographic envelope.")
        name = " ".join((tags.get("name:en") or tags.get("name") or "").split())[:200] or None
        records[(osm_type, osm_id)] = {"osm_type": osm_type, "osm_id": osm_id, "category": category,
                                      "name": name, "lat": lat, "lon": lon}
    if not records:
        raise ValueError("No matching facility features were found.")
    return source_at, list(records.values())


INSERT = text("""
    INSERT INTO critical_facilities (snapshot_sha256, osm_type, osm_id, category, name, point)
    SELECT :checksum, candidate.osm_type, candidate.osm_id, candidate.category, candidate.name, point.geom::geography
    FROM jsonb_to_recordset(CAST(:features AS jsonb)) AS candidate(
        osm_type text, osm_id bigint, category text, name text, lat float, lon float
    )
    CROSS JOIN LATERAL (SELECT ST_SetSRID(ST_MakePoint(candidate.lon, candidate.lat), 4326) AS geom) AS point
    JOIN geo_boundaries AS boundary ON boundary.city_id = 'IN-CH' AND ST_Covers(boundary.geom, point.geom)
    ON CONFLICT DO NOTHING
""")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--retrieved-at", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    source_at, records = load_snapshot(args.snapshot, args.sha256)
    if args.retrieved_at.tzinfo is None or not source_at <= args.retrieved_at <= datetime.now(UTC):
        parser.error("Supply the actual retrieval time with its UTC offset.")
    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"timeout": 3})
    try:
        with engine.begin() as connection:
            params = {"checksum": args.sha256, "source_at": source_at, "retrieved_at": args.retrieved_at}
            connection.execute(text("""
                INSERT INTO facility_snapshots (sha256, city_id, source_url, source_at, retrieved_at)
                VALUES (:checksum, 'IN-CH', 'https://www.openstreetmap.org/copyright', :source_at, :retrieved_at)
                ON CONFLICT DO NOTHING
            """), params)
            added = connection.execute(INSERT, {**params, "features": json.dumps(records)}).rowcount
            total = connection.execute(text("""
                SELECT count(*) FROM critical_facilities WHERE snapshot_sha256 = :checksum
            """), params).scalar_one()
            if not total:
                raise ValueError("No feature falls within the loaded Chandigarh boundary.")
    finally:
        engine.dispose()
    print(json.dumps({"source_features": len(records), "in_pilot_boundary": total, "inserted": added}))


if __name__ == "__main__":
    main()
