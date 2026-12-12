import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import create_engine, text


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/project-sidewalk/chandigarh-region-18-2026-12-09.geojson"
NORMALIZED = ROOT / "data/samples/project-sidewalk/chandigarh-region-18-2026-12-09.json"
SOURCE_SHA256 = "7f659b8ad475e9c4d86bf21035120628c8b6a18c16171a7e684b28f00ecbe805"
NORMALIZED_SHA256 = "285864ce6ee4c5130b68d5c3044664e1388df5c8654baf3c7e13478bf93dee53"
PROVENANCE = {
    "source": "Project Sidewalk",
    "source_url": "https://sidewalk-chandigarh.cs.washington.edu/v3/api/rawLabels?regionId=18&filetype=geojson",
    "license": "CC0 1.0",
    "region_id": 18,
    "region_name": "Sector 28",
    "retrieved_at": "2026-12-09T19:22:53+05:30",
    "source_sha256": SOURCE_SHA256,
    "source_record_count": 47,
    "observation_kind": "historical_street_imagery_label",
}

VoteCount = Annotated[int, Field(strict=True, ge=0)]


class Label(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label_id: Annotated[int, Field(strict=True, gt=0)]
    label_type: Literal["CurbRamp", "NoCurbRamp", "Crosswalk", "SurfaceProblem", "Obstacle", "Signal", "NoSidewalk", "Other"]
    label_created_at: AwareDatetime
    image_capture_month: Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")] | None
    imagery_provider: Literal["gsv", "mapillary", "panoramax", "infra3d"] | None
    source_correct: Annotated[bool, Field(strict=True)] | None
    agree_count: VoteCount
    disagree_count: VoteCount
    unsure_count: VoteCount
    longitude: Annotated[float, Field(strict=True, ge=-180, le=180)]
    latitude: Annotated[float, Field(strict=True, ge=-90, le=90)]


def normalize_snapshot() -> list[Label]:
    source = RAW.read_bytes()
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError("The original response does not match the audited snapshot.")
    snapshot = json.loads(source)
    if snapshot["type"] != "FeatureCollection":
        raise ValueError("The Project Sidewalk snapshot must be a FeatureCollection.")

    labels = []
    for item in snapshot["features"]:
        properties = item["properties"]
        geometry = item["geometry"]
        if geometry["type"] != "Point" or properties["region_id"] != PROVENANCE["region_id"]:
            raise ValueError("Unexpected geometry type or region in the source sample.")
        longitude, latitude = geometry["coordinates"]
        labels.append(Label(
            label_id=properties["label_id"],
            label_type=properties["label_type"],
            label_created_at=properties["time_created"],
            image_capture_month=properties["image_capture_date"],
            imagery_provider=properties["pano_source"],
            source_correct=properties["correct"],
            agree_count=properties["agree_count"],
            disagree_count=properties["disagree_count"],
            unsure_count=properties["unsure_count"],
            longitude=longitude,
            latitude=latitude,
        ))
    return sorted(labels, key=lambda label: label.label_id)


INSERT_LABELS = text("""
    INSERT INTO sidewalk_labels (sample_sha256, label_id, label_type, label_created_at,
        image_capture_month, imagery_provider, source_correct, agree_count, disagree_count, unsure_count, geom)
    SELECT :sha256, label_id, label_type, label_created_at, image_capture_month, imagery_provider,
           source_correct, agree_count, disagree_count, unsure_count, ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
    FROM jsonb_to_recordset(CAST(:labels AS jsonb)) AS label(label_id bigint, label_type text,
        label_created_at timestamptz, image_capture_month text, imagery_provider text, source_correct boolean,
        agree_count integer, disagree_count integer, unsure_count integer, longitude double precision, latitude double precision)
    ON CONFLICT (sample_sha256, label_id) DO NOTHING
""")


def load_sample(labels: list[Label]) -> None:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before loading the historical sample.")

    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO sidewalk_samples (sha256, city_id, retrieved_at, provenance)
            VALUES (:sha256, 'IN-CH', CAST(:retrieved_at AS timestamptz), CAST(:provenance AS jsonb))
            ON CONFLICT (sha256) DO NOTHING
        """), {"sha256": SOURCE_SHA256, "retrieved_at": PROVENANCE["retrieved_at"], "provenance": json.dumps(PROVENANCE)})
        inserted = connection.execute(INSERT_LABELS, {
            "sha256": SOURCE_SHA256, "labels": json.dumps([label.model_dump(mode="json") for label in labels]),
        }).rowcount
        count, outside = connection.execute(text("""
            SELECT count(*), count(*) FILTER (WHERE NOT ST_Covers(boundary.geom, label.geom))
            FROM sidewalk_labels AS label
            JOIN sidewalk_samples AS sample ON sample.sha256 = label.sample_sha256
            JOIN geo_boundaries AS boundary ON boundary.city_id = sample.city_id
            WHERE sample.sha256 = :sha256
        """), {"sha256": SOURCE_SHA256}).one()
        if count != len(labels) or outside:
            raise ValueError(f"Historical sample load failed validation ({count} stored, {outside} outside the pilot boundary).")

    print(f"Project Sidewalk Sector 28: {count} stored labels, {inserted} inserted, {outside} outside the pilot boundary.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load the audited Sector 28 historical sidewalk sample.")
    parser.add_argument("--prepare", action="store_true", help="Write the public sample from the ignored original response, without loading PostgreSQL.")
    args = parser.parse_args()
    if args.prepare:
        labels = normalize_snapshot()
        records = json.dumps([label.model_dump(mode="json") for label in labels], indent=2) + "\n"
    else:
        records = NORMALIZED.read_text(encoding="utf-8")
        labels = TypeAdapter(list[Label]).validate_json(records)
    if hashlib.sha256(records.encode("utf-8")).hexdigest() != NORMALIZED_SHA256:
        raise ValueError("The normalized sample does not match the audited public records.")
    if len(labels) != PROVENANCE["source_record_count"] or len({label.label_id for label in labels}) != len(labels):
        raise ValueError("Historical sample count or label IDs do not match the audit.")

    if args.prepare:
        NORMALIZED.parent.mkdir(parents=True, exist_ok=True)
        NORMALIZED.write_text(records, encoding="utf-8", newline="\n")
        print(f"Wrote {len(labels)} labels with public fields only.")
    else:
        load_sample(labels)
