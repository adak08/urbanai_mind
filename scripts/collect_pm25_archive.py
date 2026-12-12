"""Collect validated daily OpenAQ files for the two audited Chandigarh sensors."""

import argparse
import csv
import gzip
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from sqlalchemy import create_engine, text

from scripts.audit_openaq_sample import IST, RAW, STATIONS


ARCHIVE = "https://openaq-data-archive.s3.amazonaws.com/records/csv.gz"
MAX_FILE_BYTES = 512 * 1024
SAMPLE = text("""
    INSERT INTO pm25_samples (sha256, city_id, local_day, location_id, sensor_id, station_name, geom, retrieved_at, archive_url)
    SELECT :digest, city_id, :day, :location, :sensor, :name, point.geom, :retrieved, :url
    FROM geo_boundaries CROSS JOIN
        (SELECT ST_SetSRID(ST_MakePoint(:lon,:lat),4326) AS geom) AS point
    WHERE city_id = 'IN-CH' AND ST_Covers(geo_boundaries.geom, point.geom)
    ON CONFLICT (sha256) DO NOTHING
""")
READINGS = text("""
    INSERT INTO pm25_readings (sample_sha256, observed_at, concentration_ug_m3)
    SELECT sample.sha256, reading.observed_at, reading.value
    FROM pm25_samples AS sample
    CROSS JOIN jsonb_to_recordset(CAST(:readings AS jsonb)) AS reading(observed_at timestamptz, value numeric)
    WHERE sample.sha256 = :digest
    ON CONFLICT DO NOTHING
""")


def validated_rows(data, station, day):
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        decoded = stream.read(3_000_001)
    if len(decoded) > 3_000_000:
        raise ValueError("Archive decoded size exceeds the limit")
    records = {}
    for item in csv.DictReader(io.StringIO(decoded.decode("utf-8-sig"))):
        if item["parameter"] != "pm25" or item["sensors_id"] != station.sensor_id:
            continue
        value = Decimal(item["value"])
        stamp = datetime.fromisoformat(item["datetime"])
        if (item["location_id"] != station.location_id or item["units"] not in {"µg/m³", "μg/m³"}
                or stamp.tzinfo is None or stamp.astimezone(IST).date() != day
                or abs(float(item["lat"]) - float(station.latitude)) > 0.001
                or abs(float(item["lon"]) - float(station.longitude)) > 0.001):
            raise ValueError("Unexpected sensor location, units or daily time window")
        if not value.is_finite() or value < 0:
            continue
        if stamp in records and records[stamp] != value:
            raise ValueError("Conflicting duplicate observations")
        records[stamp] = value
    return [{"observed_at": stamp.isoformat(), "value": str(value)} for stamp, value in sorted(records.items())]


def retrieve(job):
    station, day = job
    filename = f"location-{station.location_id}-{day:%Y%m%d}.csv.gz"
    url = f"{ARCHIVE}/locationid={station.location_id}/year={day:%Y}/month={day:%m}/{filename}"
    path = RAW / filename
    try:
        if path.exists():
            if path.stat().st_size > MAX_FILE_BYTES:
                return "invalid", None
            data = path.read_bytes()
            retrieved = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        else:
            with urlopen(url, timeout=8) as response:
                data = response.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                return "invalid", None
            retrieved = datetime.now(UTC)
        records = validated_rows(data, station, day)
        if not records:
            return "empty", None
        if not path.exists():
            path.write_bytes(data)
        return "validated", {
            "digest": sha256(data).hexdigest(), "day": day, "location": int(station.location_id),
            "sensor": int(station.sensor_id), "name": station.name, "lat": float(station.latitude),
            "lon": float(station.longitude), "retrieved": retrieved, "url": url, "readings": json.dumps(records),
            "record_count": len(records),
        }
    except HTTPError as error:
        return "missing" if error.code == 404 else "unavailable", None
    except (URLError, TimeoutError):
        return "unavailable", None
    except (ArithmeticError, KeyError, EOFError, OSError, TypeError, ValueError):
        return "invalid", None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    count = (args.through - args.start).days + 1
    if not 1 <= count <= 180 or args.through >= date.today():
        parser.error("Choose up to 180 completed historical days.")
    RAW.mkdir(parents=True, exist_ok=True)
    summary = {"validated": 0, "missing": 0, "empty": 0, "invalid": 0, "unavailable": 0,
               "validated_observations": 0, "new_observations": 0}
    jobs = [(station, args.start + timedelta(days=offset)) for offset in range(count) for station in STATIONS]
    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"timeout": 3})
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for status, item in pool.map(retrieve, jobs):
                summary[status] += 1
                if item is not None:
                    with engine.begin() as connection:
                        connection.execute(SAMPLE, item)
                        summary["new_observations"] += connection.execute(READINGS, item).rowcount
                    summary["validated_observations"] += item["record_count"]
    finally:
        engine.dispose()
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
