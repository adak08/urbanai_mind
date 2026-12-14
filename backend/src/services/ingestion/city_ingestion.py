"""Reviewed source registration, staging and transactional publication."""

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from uuid import uuid4
from backend.src.schemas.ingestion_formats import Extraction
from backend.src.services.ingestion.formats import MAX_BYTES, extract_rows


from backend.src.repositories.city_ingestion import (
    insert_snapshot_records,
    insert_source,
    lock_active_snapshot,
    lock_source,
    publish_snapshot,
    record_staging_check,
    registered_source,
    set_active_snapshot,
    snapshot_retrieved_at,
    snapshot_source,
    stored_snapshot,
    upsert_snapshot,
)

CATEGORIES = ("demographics", "roads", "footpaths", "drainage", "water_quality", "projects")


def register(connection, source, actor=None, *, adapter=None):
    params = source.model_dump() | {"actor": actor, "adapter": adapter}
    result = insert_source(connection, params)
    if not result.rowcount:
        previous = registered_source(connection, params).mappings().one()
        if any(previous[key] != value for key, value in params.items() if key != "actor"):
            raise ValueError("This source key already has different registered metadata.")


def stage(connection, source_key, raw, format_name, options, *, reviewed_adapter=False):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Snapshot must be between 1 byte and 16 MiB.")
    if not reviewed_adapter:
        extract_rows(raw, format_name, options)
    lock_source(connection, {"source": source_key})
    params = {"id": uuid4(), "source": source_key, "sha": sha256(raw).hexdigest(), "raw": raw,
              "format": format_name, "options": options.model_dump_json()}
    snapshot_id = upsert_snapshot(connection, params).scalar_one()
    record_staging_check(connection, {"id": snapshot_id, "source": source_key})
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


def publish(connection, snapshot_id, review, actor=None, *, known_rows=None, clip=False):
    source_key = snapshot_source(connection, {"id": snapshot_id}).scalar_one_or_none()
    if source_key is None:
        raise LookupError("Unknown snapshot.")
    active = lock_active_snapshot(connection, {"source": source_key}).scalar_one()
    snapshot = stored_snapshot(connection, {"id": snapshot_id}).mappings().one()
    if snapshot["reviewed_at"] is not None:
        if active == snapshot_id and snapshot["mapping"] == review.mapping.model_dump():
            return
        raise ValueError("This snapshot already has a recorded review.")
    if active is not None and snapshot_retrieved_at(connection, {"id": active}).scalar_one() > snapshot["retrieved_at"]:
        raise ValueError("A newer snapshot is already published.")
    rows = known_rows if known_rows is not None else extract_rows(snapshot["raw"], snapshot["format"], Extraction(**snapshot["options"]))
    accepted = 0
    for row in normalize(rows, review.mapping):
        result = insert_snapshot_records(connection, row | {"snapshot": snapshot_id, "clip": clip})
        if not result.rowcount and not clip:
            raise ValueError(f"Geometry falls outside the verified Chandigarh pilot boundary at {row['locator']}.")
        accepted += result.rowcount
    if not accepted:
        raise ValueError("No records passed the source and boundary checks.")
    publish_snapshot(connection, {"id": snapshot_id, "actor": actor, "note": review.note, "mapping": review.mapping.model_dump_json()})
    set_active_snapshot(connection, {"id": snapshot_id, "source": source_key})
