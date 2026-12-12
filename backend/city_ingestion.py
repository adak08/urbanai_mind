"""Reviewed source registration, staging and transactional publication."""

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text

from backend.city_ingestion_formats import Extraction, Mapping, MAX_BYTES, extract_rows


Category = Literal["demographics", "roads", "footpaths", "drainage", "water_quality", "projects"]
Format = Literal["csv", "xlsx", "json", "pdf"]
CATEGORIES = ("demographics", "roads", "footpaths", "drainage", "water_quality", "projects")


class Source(BaseModel, extra="forbid", str_strip_whitespace=True):
    source_key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    category: Category
    title: str = Field(min_length=1, max_length=220)
    publisher: str = Field(min_length=1, max_length=160)
    source_url: str = Field(max_length=400)
    rights: str = Field(min_length=1, max_length=240)
    coverage: str = Field(min_length=1, max_length=300)
    observed_on: date | None = None
    refresh_days: int = Field(0, ge=0, le=3650)

    @field_validator("source_url")
    @classmethod
    def public_source_url(cls, value):
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or "\\" in value
                or any(ord(char) <= 32 for char in value)):
            raise ValueError("An HTTPS source URL without credentials is required.")
        return value


class Review(BaseModel, extra="forbid", str_strip_whitespace=True):
    mapping: Mapping
    note: str = Field(min_length=4, max_length=500)
    approved: Literal[True]


class Rejection(BaseModel, extra="forbid", str_strip_whitespace=True):
    note: str = Field(min_length=4, max_length=500)


def register(connection, source, actor=None, *, adapter=None):
    params = source.model_dump() | {"actor": actor, "adapter": adapter}
    result = connection.execute(text("""INSERT INTO city_ingestion_sources
        (source_key, category, title, publisher, source_url, rights, coverage, observed_on, refresh_days, adapter, registered_by)
        VALUES (:source_key,:category,:title,:publisher,:source_url,:rights,:coverage,:observed_on,:refresh_days,:adapter,:actor)
        ON CONFLICT(source_key) DO NOTHING"""), params)
    if not result.rowcount:
        previous = connection.execute(text("SELECT * FROM city_ingestion_sources WHERE source_key=:source_key"), params).mappings().one()
        if any(previous[key] != value for key, value in params.items() if key != "actor"):
            raise ValueError("This source key already has different registered metadata.")


def stage(connection, source_key, raw, format_name, options, *, reviewed_adapter=False):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Snapshot must be between 1 byte and 16 MiB.")
    if not reviewed_adapter:
        extract_rows(raw, format_name, options)
    connection.execute(text("SELECT 1 FROM city_ingestion_sources WHERE source_key=:source FOR UPDATE"),
                       {"source": source_key})
    params = {"id": uuid4(), "source": source_key, "sha": sha256(raw).hexdigest(), "raw": raw,
              "format": format_name, "options": options.model_dump_json()}
    snapshot_id = connection.execute(text("""INSERT INTO city_ingestion_snapshots AS snapshot
        (id,source_key,sha256,raw,format,options) VALUES (:id,:source,:sha,:raw,:format,CAST(:options AS jsonb))
        ON CONFLICT(source_key,sha256,format,options) DO UPDATE SET sha256=EXCLUDED.sha256 RETURNING snapshot.id"""), params).scalar_one()
    connection.execute(text("""UPDATE city_ingestion_sources AS source SET last_checked_at=now(),
        last_status=CASE WHEN source.active_snapshot = snapshot.id THEN 'unchanged'
                         WHEN snapshot.reviewed_at IS NULL THEN 'awaiting_review'
                         WHEN snapshot.mapping IS NULL THEN 'rejected' ELSE 'superseded' END
        FROM city_ingestion_snapshots AS snapshot WHERE source.source_key=:source AND snapshot.id=:id"""),
                       {"id": snapshot_id, "source": source_key})
    return snapshot_id


def normalize(rows, mapping):
    fields = mapping.model_dump(exclude_none=True)
    columns = set().union(*rows) - {"_locator"}
    if not set(fields.values()) <= columns or bool(mapping.latitude) != bool(mapping.longitude) or (mapping.geometry and mapping.latitude):
        raise ValueError("Mapping must reference existing columns and use one coordinate format.")
    if bool(mapping.value) != bool(mapping.unit) or (mapping.value and not mapping.metric):
        raise ValueError("Numeric data requires a metric and unit mapping.")
    seen = set()
    for row in rows:
        mapped = {key: row.get(column) for key, column in fields.items()}
        locator = row.get("_locator", "")

        def clean(value, limit):
            if value is None or str(value).strip().casefold() in ("", "n/a", "na", "--", "null"):
                return None
            if isinstance(value, (list, dict, bool)) or len(str(value)) > limit or "\x00" in str(value):
                raise ValueError(f"Unsupported value at {locator}.")
            return str(value).strip()

        external_id, label = clean(mapped.get("external_id"), 160), clean(mapped.get("label"), 1200)
        if not external_id or not label or external_id in seen:
            raise ValueError(f"Missing or duplicated identifier, or missing label at {locator}.")
        seen.add(external_id)
        metric, unit = clean(mapped.get("metric"), 100), clean(mapped.get("unit"), 80)
        raw_value = clean(mapped.get("value"), 40)
        try:
            value = Decimal(raw_value) if raw_value is not None else None
            if value is not None and (not value.is_finite() or abs(value) >= Decimal("1e15") or not metric or not unit):
                raise ValueError
            when = mapped.get("observed_on")
            observed_on = date.fromisoformat(str(when)[:10]) if isinstance(when, date) else date.fromisoformat(when) if when else None
            geom = mapped.get("geometry")
            if isinstance(geom, str) and geom.strip():
                geom = json.loads(geom)
            longitude, latitude = mapped.get("longitude"), mapped.get("latitude")
            if longitude not in (None, "") or latitude not in (None, ""):
                geom = {"type": "Point", "coordinates": [float(longitude), float(latitude)]}
            if geom is not None and (not isinstance(geom, dict) or geom.get("type") not in {"Point", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}
                                     or set(geom) != {"type", "coordinates"}):
                raise ValueError
            geometry = json.dumps(geom, allow_nan=False) if geom is not None else None
        except (TypeError, InvalidOperation, ValueError, OverflowError):
            raise ValueError(f"Invalid numeric value, date, or WGS84 geometry at {locator}.") from None
        yield {"external_id": external_id, "label": label, "metric": metric, "value": value, "unit": unit,
               "status": clean(mapped.get("status"), 160), "observed_on": observed_on, "locator": locator, "geometry": geometry}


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


def publish(connection, snapshot_id, review, actor=None, *, known_rows=None, clip=False):
    source_key = connection.execute(text("SELECT source_key FROM city_ingestion_snapshots WHERE id=:id"), {"id": snapshot_id}).scalar_one_or_none()
    if source_key is None:
        raise LookupError("Unknown snapshot.")
    active = connection.execute(text("SELECT active_snapshot FROM city_ingestion_sources WHERE source_key=:source FOR UPDATE"),
                                {"source": source_key}).scalar_one()
    snapshot = connection.execute(text("SELECT * FROM city_ingestion_snapshots WHERE id=:id"), {"id": snapshot_id}).mappings().one()
    if snapshot["reviewed_at"] is not None:
        if active == snapshot_id and snapshot["mapping"] == review.mapping.model_dump():
            return
        raise ValueError("This snapshot already has a recorded review.")
    if active is not None and connection.execute(text("SELECT retrieved_at FROM city_ingestion_snapshots WHERE id=:id"),
                                                  {"id": active}).scalar_one() > snapshot["retrieved_at"]:
        raise ValueError("A newer snapshot is already published.")
    rows = known_rows if known_rows is not None else extract_rows(snapshot["raw"], snapshot["format"], Extraction(**snapshot["options"]))
    accepted = 0
    for row in normalize(rows, review.mapping):
        result = connection.execute(INSERT_RECORD, row | {"snapshot": snapshot_id, "clip": clip})
        if not result.rowcount and not clip:
            raise ValueError(f"Geometry falls outside the verified Chandigarh pilot boundary at {row['locator']}.")
        accepted += result.rowcount
    if not accepted:
        raise ValueError("No records passed the source and boundary checks.")
    connection.execute(text("""UPDATE city_ingestion_snapshots SET reviewed_at=now(), reviewed_by=:actor,
        review_note=:note,mapping=CAST(:mapping AS jsonb) WHERE id=:id"""),
                       {"id": snapshot_id, "actor": actor, "note": review.note, "mapping": review.mapping.model_dump_json()})
    connection.execute(text("UPDATE city_ingestion_sources SET active_snapshot=:id,last_status='published' WHERE source_key=:source"),
                       {"id": snapshot_id, "source": source_key})
