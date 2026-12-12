"""Verify the two local OpenAQ archive files used in the Chandigarh station audit."""

import csv
import gzip
import hashlib
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple


RAW = Path(__file__).resolve().parents[1] / "data/raw/openaq"
IST = timezone(timedelta(hours=5, minutes=30))
DAY = datetime(2025, 8, 10, tzinfo=IST)
SLOTS = {DAY + timedelta(minutes=15 * index) for index in range(96)}


class Station(NamedTuple):
    location_id: str
    sensor_id: str
    name: str
    latitude: str
    longitude: str
    sha256: str


STATIONS = (
    Station("10914", "12235976", "Sector-25, Chandigarh - CPCC-3379620", "30.751462", "76.762879",
     "650f32d28a056a54224506b96c8fec00f71eb751e8222e43eda5fccc21b7ce8d"),
    Station("278418", "12237008", "Sector-53, Chandigarh - CPCC-3379740", "30.719859", "76.738637",
     "e053b8a17f1c43d65f5eb15c8e26b20552a13b6903fc96ed0066d8540b00ba30"),
)


def read_samples(station: Station) -> dict[datetime, Decimal]:
    location_id, sensor_id, name, latitude, longitude, expected_hash = station
    path = RAW / f"location-{location_id}-20250810.csv.gz"
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise ValueError(f"{path.name}: source checksum changed.")

    samples = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["parameter"] != "pm25":
                continue
            if (row["location_id"], row["sensors_id"], row["location"], row["lat"], row["lon"], row["units"]) != (
                location_id, sensor_id, name, latitude, longitude, "\N{MICRO SIGN}g/m\N{SUPERSCRIPT THREE}",
            ):
                raise ValueError(f"{path.name}: unexpected location, PM2.5 sensor, or units.")
            timestamp = datetime.fromisoformat(row["datetime"])
            if timestamp.utcoffset() != IST.utcoffset(None) or timestamp not in SLOTS or timestamp in samples:
                raise ValueError(f"{path.name}: unexpected or duplicate timestamp {row['datetime']}.")
            value = Decimal(row["value"])
            if not value.is_finite() or value < 0:
                raise ValueError(f"{path.name}: invalid PM2.5 concentration.")
            samples[timestamp] = value
    if not samples:
        raise ValueError(f"{path.name}: no PM2.5 records.")
    return samples


def audit_station(station: Station) -> None:
    samples = read_samples(station)
    print(f"{station.name}: sensor {station.sensor_id} at {station.latitude}, {station.longitude}")
    print(f"  {len(samples)}/96 quarter-hour timestamps, {len(SLOTS - samples.keys())} missing, no duplicates.")
    first, last = min(samples), max(samples)
    print(f"  Archive coverage (IST): {first.isoformat()} through {last.isoformat()}")
    print(f"  Archive coverage (UTC): {first.astimezone(UTC).isoformat()} through {last.astimezone(UTC).isoformat()}")


if __name__ == "__main__":
    for station in STATIONS:
        audit_station(station)
