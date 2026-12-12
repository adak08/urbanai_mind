import argparse
import hashlib
import json
from pathlib import Path


def boundary_feature(snapshot: bytes) -> dict:
    elements = json.loads(snapshot)["elements"]
    relation = next(
        item for item in elements if item["type"] == "relation" and item["id"] == 1942809
    )
    tags = relation["tags"]
    expected_tags = {
        "boundary": "administrative",
        "admin_level": "4",
        "ISO3166-2": "IN-CH",
    }
    if any(tags.get(key) != value for key, value in expected_tags.items()):
        raise ValueError("The source does not identify the Chandigarh UT boundary.")

    ways = {item["id"]: item["nodes"] for item in elements if item["type"] == "way"}
    nodes = {
        item["id"]: (item["lon"], item["lat"])
        for item in elements
        if item["type"] == "node"
    }
    parts = []
    for member in relation["members"]:
        if (member["type"], member["role"]) == ("node", "admin_centre"):
            continue
        if (member["type"], member["role"]) != ("way", "outer"):
            raise ValueError("Unexpected boundary member. Review the source geometry.")
        parts.append(ways[member["ref"]])

    if not parts or any(len(way) < 2 for way in parts):
        raise ValueError("The source does not contain complete outer ways.")
    ring = parts.pop(0).copy()
    while parts:
        tail = ring[-1]
        matches = [index for index, way in enumerate(parts) if tail in (way[0], way[-1])]
        if len(matches) != 1 or tail == ring[0]:
            raise ValueError("The outer ways do not form one unambiguous ring.")
        way = parts.pop(matches[0])
        ring.extend(way[1:] if way[0] == tail else way[-2::-1])
    if ring[0] != ring[-1] or len(ring) < 4:
        raise ValueError("The assembled boundary ring is incomplete.")

    coordinates = [nodes[node_id] for node_id in ring]
    if any(not (-180 <= lon <= 180 and -90 <= lat <= 90) for lon, lat in coordinates):
        raise ValueError("A boundary coordinate falls outside the WGS84 range.")
    winding = sum(
        lon * next_lat - next_lon * lat
        for (lon, lat), (next_lon, next_lat) in zip(coordinates, coordinates[1:])
    )
    if winding < 0:
        coordinates.reverse()

    longitudes, latitudes = zip(*coordinates)
    return {
        "type": "Feature",
        "id": "IN-CH",
        "bbox": [min(longitudes), min(latitudes), max(longitudes), max(latitudes)],
        "properties": {
            "name": "Chandigarh",
            "administrative_type": "union territory",
            "validation_status": "candidate",
            "osm_relation_id": relation["id"],
            "osm_relation_version": relation["version"],
            "osm_relation_timestamp": relation["timestamp"],
            "source_sha256": hashlib.sha256(snapshot).hexdigest(),
            "source_url": "https://www.openstreetmap.org/relation/1942809",
            "attribution": "© OpenStreetMap contributors",
            "license": "https://opendatacommons.org/licenses/odbl/1-0/",
        },
        "geometry": {"type": "Polygon", "coordinates": [coordinates]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare the audited Chandigarh UT boundary.")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("geojson", type=Path)
    args = parser.parse_args()
    feature = boundary_feature(args.snapshot.read_bytes())
    args.geojson.write_text(json.dumps(feature, ensure_ascii=False) + "\n", encoding="utf-8")
