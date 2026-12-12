"""Allowlisted Chandigarh source adapters and scheduled update checks."""

import json
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from sqlalchemy import text

from backend.city_ingestion import stage
from backend.city_ingestion_formats import Extraction, MAX_BYTES, extract_rows
from backend.copilot_llm import NoRedirect


OSM_URL = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
OSM_QUERY = ('[out:json][timeout:20];(way[highway~"^(primary|secondary|tertiary)$"](30.66,76.69,30.80,76.85);'
             'way[highway~"^(footway|pedestrian)$"](30.66,76.69,30.80,76.85);'
             'way[waterway~"^(drain|ditch)$"](30.66,76.69,30.80,76.85););out geom;')
OSM_TAGS = {"roads": {"primary", "secondary", "tertiary"}, "footpaths": {"footway", "pedestrian"},
            "drainage": {"drain", "ditch"}}


def known_snapshot_rows(adapter, category, raw):
    if adapter == "osm-infrastructure":
        payload = json.loads(raw)
        if payload.get("remark") or not isinstance(payload.get("elements"), list):
            raise ValueError("Incomplete OSM query response.")
        timestamp = payload["osm3s"]["timestamp_osm_base"][:10]
        result = []
        for feature in payload["elements"]:
            tags = feature.get("tags", {})
            tag = tags.get("waterway") if category == "drainage" else tags.get("highway")
            if feature.get("type") != "way" or tag not in OSM_TAGS[category]:
                continue
            coordinates = [[node["lon"], node["lat"]] for node in feature["geometry"]]
            if len(coordinates) < 2:
                raise ValueError("Mapped way is missing its line geometry.")
            result.append({"id": f"way-{feature['id']}", "label": tags.get("name") or tag,
                           "status": f"OSM mapped {tag}", "date": timestamp,
                           "geometry": {"type": "LineString", "coordinates": coordinates}, "_locator": f"OSM way {feature['id']}"})
        if not result:
            raise ValueError("OSM returned no matching features.")
        return result
    if adapter == "census-2011":
        records = []
        for row in extract_rows(raw, "xlsx", Extraction(sheet="EB-0401")):
            level = row.get("Level")
            if level not in {"DISTRICT", "WARD"}:
                continue
            identity = f"district-{row['TRU'].lower()}" if level == "DISTRICT" else f"ward-{row['Town/Village']}-{row['Ward']}"
            records.append({"id": identity, "label": f"{row['Name']} ({row['TRU']}, 2011 Census)",
                            "metric": "Population", "value": row['TOT_P'], "unit": "people",
                            "status": level, "_locator": row['_locator']})
        if not any(r["id"] == "district-total" and r["value"] == 1055450 for r in records):
            raise ValueError("Census workbook does not match the expected Chandigarh series.")
        return records
    if adapter == "projects-2024":
        import pymupdf

        records = []
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            for index in (2, 3):
                for table in document[index].find_tables().tables:
                    for row in table.extract():
                        if len(row) not in {3, 4} or not (row[0] or "").isdigit() or not row[1]:
                            continue
                        status = "completed list" if len(row) == 3 else "ongoing list"
                        records.append({"id": f"{'completed' if len(row)==3 else 'ongoing'}-{int(row[0]):02}",
                                        "label": " ".join(row[1].split()), "metric": "Reported total cost",
                                        "value": row[2], "unit": "INR crore", "date": "2024-12-03",
                                        "status": status, "_locator": f"page {index+1}, project {row[0]}"})
        if len(records) != 36:
            raise ValueError("The parliamentary annexures did not yield the expected 36 projects.")
        return records
    if adapter == "sukhna-2020":
        import pymupdf
        from calendar import month_name

        months = {month[:3]: index for index, month in enumerate(month_name) if month}
        records = []
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            rows = document[34].find_tables().tables[0].extract()
            if rows[-2][2:7] != ["Temp", "DO", "pH", "Conduc i t vity", "BOD"]:
                raise ValueError("The report does not match the reviewed water-quality column layout.")
            for row in rows:
                month = months.get((row[1] or "")[:3])
                if not month:
                    continue
                for column, metric, unit in ((3, "Dissolved oxygen", "mg/L"), (4, "pH", "unitless"), (6, "Biochemical oxygen demand", "mg/L")):
                    value = row[column]
                    qualifier = "Historical monthly measurement"
                    if value == "--" or (value and value.startswith("<")):
                        qualifier, value = ("Unreported" if value == "--" else f"Reported as {value} {unit}"), None
                    records.append({"id": f"{month:02d}-{column}", "label": f"Sukhna Lake, {month_name[month]} 2020",
                                    "metric": metric, "value": value, "unit": unit, "status": qualifier,
                                    "_locator": "PDF page 35, printed page 105, Table 41"})
        if len(records) != 36:
            raise ValueError("The source did not yield the expected twelve monthly rows.")
        return records
    raise ValueError("Source adapter is unavailable.")


def refresh_sources(engine, *, source_key=None):
    """Fetch only the fixed public OSM query. Changed files await administrator review."""
    with engine.begin() as connection:
        due = connection.execute(text("""SELECT source_key, category FROM city_ingestion_sources
            WHERE adapter='osm-infrastructure' AND refresh_days>0
              AND (CAST(:source AS text) IS NULL OR source_key=:source)
              AND (last_checked_at IS NULL OR last_checked_at < now()-make_interval(days=>CASE
                   WHEN last_status='failed' THEN 1 ELSE refresh_days END))
            ORDER BY source_key FOR UPDATE SKIP LOCKED"""), {"source": source_key}).mappings().all()
        for source in due:
            connection.execute(text("UPDATE city_ingestion_sources SET last_checked_at=now(),last_status='checking' WHERE source_key=:source_key"), dict(source))
    if not due:
        return {"staged": 0, "unchanged": 0, "failed": 0}
    try:
        url = OSM_URL + "?" + urlencode({"data": OSM_QUERY})
        with build_opener(NoRedirect()).open(Request(url, headers={"User-Agent": "UrbanMindAI-Chandigarh-pilot/1.0"}), timeout=30) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Snapshot exceeds the source size limit.")
        staged = unchanged = 0
        with engine.begin() as connection:
            for source in due:
                rows = known_snapshot_rows("osm-infrastructure", source["category"], raw)
                previous = connection.execute(text("""SELECT p.raw,p.id=s.active_snapshot AS active,p.reviewed_at
                    FROM city_ingestion_sources s JOIN city_ingestion_snapshots p USING(source_key)
                    WHERE s.source_key=:source_key ORDER BY p.retrieved_at DESC LIMIT 1
                """), dict(source)).mappings().one_or_none()
                if previous and osm_way_content(rows) == osm_way_content(
                    known_snapshot_rows("osm-infrastructure", source["category"], previous["raw"])
                ):
                    state = "unchanged" if previous["active"] else "awaiting_review" if previous["reviewed_at"] is None else "rejected"
                    connection.execute(text("""UPDATE city_ingestion_sources SET last_status=:state
                        WHERE source_key=:source_key"""), dict(source) | {"state": state})
                    unchanged += 1
                    continue
                stage(connection, source["source_key"], raw, "json", Extraction(), reviewed_adapter=True)
                staged += 1
        return {"staged": staged, "unchanged": unchanged, "failed": 0}
    except Exception:
        with engine.begin() as connection:
            for source in due:
                connection.execute(text("UPDATE city_ingestion_sources SET last_status='failed' WHERE source_key=:source_key"), dict(source))
        return {"staged": 0, "unchanged": 0, "failed": len(due)}


def osm_way_content(rows):
    return {row["id"]: (row["label"], row["status"], row["geometry"]) for row in rows}
