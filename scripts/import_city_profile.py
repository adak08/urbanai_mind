"""Validate and import the fixed public Chandigarh profile sources from local snapshots."""

import argparse
import os
from hashlib import sha256
from pathlib import Path

from sqlalchemy import create_engine, text

from backend.src.schemas.city_ingestion import Review, Source
from backend.src.services.ingestion.city_ingestion import publish, register, stage
from backend.src.schemas.ingestion_formats import Extraction, Mapping
from backend.src.services.ingestion.source_refresh import known_snapshot_rows


OSM_RIGHTS = "ODbL 1.0, attribution to OpenStreetMap contributors"
SNAPSHOT_CHECKSUMS = {
    "osm-infrastructure.json": "3d9a6922887550327ec8c32b5f53b232cb63f36bd3b684b7a63d48cd5d7ab087",
    "census-2011.xlsx": "ff221c06c41916e05715533f54622bedcafe483989840cc607fb7fdf3cd19aa8",
    "smart-city-2024.pdf": "87105c23a62ce3d6e041be14e9e114586f6b3350134888576cb7a34597be14b0",
    "environment-2021-part-3.pdf": "79d4082f7434153dbb7be0a8ff51798f9a2668ee1fdf687c0978f747881f8806",
}
OSM_SOURCES = [(category, "osm-" + category, title, coverage) for category, title, coverage in (
    ("roads", "Mapped primary, secondary and tertiary roads", "Selected OSM highway classes clipped to the approximate Chandigarh pilot boundary."),
    ("footpaths", "Mapped footways and pedestrian ways", "Selected OSM highway classes. The inventory does not measure accessibility or surface condition."),
    ("drainage", "Mapped drains and ditches", "Selected OSM waterway classes. Coverage is incomplete and excludes underground municipal networks."),
)]


def source_definitions():
    for category, key, title, coverage in OSM_SOURCES:
        yield "osm-infrastructure.json", "json", "osm-infrastructure", Source(
            source_key=key, category=category, title=title, publisher="© OpenStreetMap contributors",
            source_url="https://www.openstreetmap.org/copyright", rights=OSM_RIGHTS, coverage=coverage, refresh_days=7,
        ), Mapping(external_id="id", label="label", status="status", observed_on="date", geometry="geometry")
    yield "census-2011.xlsx", "xlsx", "census-2011", Source(
        source_key="census-2011", category="demographics", title="Chandigarh 2011 Primary Census Abstract",
        publisher="Office of the Registrar General & Census Commissioner, India",
        source_url="https://censusindia.gov.in/nada/index.php/catalog/6246", rights="Attribution to public official Census publication. Extracted factual indicators.",
        coverage="Historical Chandigarh district totals and historical census ward records. Administrative vintages can differ. No spatial redistribution.",
    ), Mapping(external_id="id", label="label", metric="metric", value="value", unit="unit", status="status")
    yield "smart-city-2024.pdf", "pdf", "projects-2024", Source(
        source_key="smart-city-2024", category="projects", title="Chandigarh Smart City project register, December 2024",
        publisher="Ministry of Housing and Urban Affairs, Lok Sabha answer 2768",
        source_url="https://sansad.in/getFile/loksabhaquestions/annex/183/AU2768_sMlB9t.pdf?source=pqals",
        rights="Attribution to public parliamentary answer. Extracted factual project indicators.",
        coverage="Reported completed and ongoing projects as of 3 December 2024. Reported project costs, not expenditure.",
    ), Mapping(external_id="id", label="label", metric="metric", value="value", unit="unit", status="status", observed_on="date")
    yield "environment-2021-part-3.pdf", "pdf", "sukhna-2020", Source(
        source_key="sukhna-water-2020", category="water_quality", title="Sukhna Lake monthly water-quality records, 2020",
        publisher="Chandigarh Pollution Control Committee, reported by Chandigarh ENVIS", source_url="https://chandigarhenvis.gov.in/sites/default/files/pdffiles/SoER_Chandigrah%202021-3.pdf#page=35",
        rights="Attribution to the public Chandigarh State of Environment Report. Extracted factual measurements.",
        coverage="Single-lake historical monthly records. No current observations or verified sampling coordinates in this table.",
    ), Mapping(external_id="id", label="label", metric="metric", value="value", unit="unit", status="status")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--source", action="append")
    args = parser.parse_args()
    engine = create_engine(os.environ["DATABASE_URL"])
    for filename, format_name, adapter, source, mapping in source_definitions():
        if args.source and source.source_key not in args.source:
            continue
        raw = (args.folder / filename).read_bytes()
        if sha256(raw).hexdigest() != SNAPSHOT_CHECKSUMS[filename]:
            raise ValueError(f"{filename} differs from the reviewed bootstrap snapshot.")
        rows = known_snapshot_rows(adapter, source.category, raw)
        with engine.begin() as connection:
            register(connection, source, adapter=adapter)
            snapshot_id = stage(connection, source.source_key, raw, format_name, Extraction(), reviewed_adapter=True)
            publish(connection, snapshot_id, Review(approved=True, mapping=mapping, note="Fixed public source adapter, dates, and coverage checked."),
                    known_rows=rows, clip=adapter == "osm-infrastructure")
            count = connection.execute(text("SELECT count(*) FROM city_profile_records WHERE snapshot_id=:id"), {"id": snapshot_id}).scalar_one()
        print(source.source_key, count)


if __name__ == "__main__":
    main()
