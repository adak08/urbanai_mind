"""Access and validate the two audited Chandigarh PM2.5 stations."""

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Station:
    location_id: int
    sensor_id: int
    name: str
    latitude: float
    longitude: float


STATIONS = (
    Station(10914, 12235976, "Sector 25", 30.751462, 76.762879),
    Station(278418, 12237008, "Sector 53", 30.719859, 76.738637),
)


BASE_URL = "https://api.openaq.org/v3"
STALE_AFTER = timedelta(hours=2)
PM25_UNIT = "\N{MICRO SIGN}g/m\N{SUPERSCRIPT THREE}"


def request_results(path: str, api_key: str) -> list[dict]:
    request = Request(BASE_URL + path, headers={"Accept": "application/json"})
    request.add_unredirected_header("X-API-Key", api_key)
    with urlopen(request, timeout=3) as response:
        if response.geturl() != request.full_url:
            raise ValueError("Unexpected OpenAQ redirect.")
        results = json.load(response)["results"]
    if not isinstance(results, list):
        raise ValueError("OpenAQ results must be a list.")
    return results


def matches_coordinates(coordinates: dict, station: Station) -> bool:
    return (
        abs(float(coordinates["latitude"]) - station.latitude) <= 0.001
        and abs(float(coordinates["longitude"]) - station.longitude) <= 0.001
    )


def validate_latest(station: Station, metadata: list[dict], latest: list[dict], now: datetime) -> tuple[str, float | None, datetime | None]:
    if len(metadata) != 1:
        raise ValueError("Expected exactly one station metadata record.")
    location = metadata[0]
    location_id, sensor_id = station.location_id, station.sensor_id
    if (
        location["id"] != location_id
        or location["country"]["code"] != "IN"
        or location["provider"]["name"] != "CPCB"
        or not matches_coordinates(location["coordinates"], station)
    ):
        raise ValueError("Station identity, provider, or coordinates differ from the Chandigarh audit.")

    sensors = [sensor["parameter"] for sensor in location["sensors"] if sensor["id"] == sensor_id]
    if len(sensors) != 1 or (sensors[0]["id"], sensors[0]["name"], sensors[0]["units"]) != (2, "pm25", PM25_UNIT):
        raise ValueError("The audited sensor is missing or its pollutant or units changed.")

    results = [item for item in latest if item["sensorsId"] == sensor_id]
    if not results:
        return "unavailable", None, None
    if len(results) != 1:
        raise ValueError("Expected a single latest record for this sensor.")
    item = results[0]
    if item["locationsId"] != location_id or not matches_coordinates(item["coordinates"], station):
        raise ValueError("The latest record does not match the audited station location.")
    value = item["value"]
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid PM2.5 concentration.")
    valid_at = datetime.fromisoformat(item["datetime"]["utc"])
    if valid_at.utcoffset() != timedelta(0) or valid_at > now:
        raise ValueError("Expected a timestamp in UTC at or before retrieval.")
    age = now - valid_at
    return ("stale" if age >= STALE_AFTER else "recent"), value, valid_at


def fetch_latest(station: Station, api_key: str) -> tuple[str, float | None, datetime | None]:
    path = f"/locations/{station.location_id}"
    metadata = request_results(path, api_key)
    latest = request_results(path + "/latest?limit=100", api_key)
    return validate_latest(station, metadata, latest, datetime.now(UTC))


def averaging_minutes(measurements: list[dict], value: float, observed_at: datetime) -> int | None:
    periods = set()
    for reading in measurements:
        parameter, period = reading["parameter"], reading["period"]
        end = datetime.fromisoformat(period["datetimeTo"]["utc"])
        if end != observed_at or reading["value"] != value or (parameter["name"], parameter["units"]) != ("pm25", PM25_UNIT):
            continue
        start = datetime.fromisoformat(period["datetimeFrom"]["utc"])
        seconds = (end - start).total_seconds()
        if start.utcoffset() == end.utcoffset() == timedelta(0) and 60 <= seconds <= 86400 and seconds % 60 == 0:
            periods.add(int(seconds // 60))
    return next(iter(periods)) if len(periods) == 1 else None


def fetch_averaging_minutes(station: Station, api_key: str, value: float, observed_at: datetime) -> int | None:
    query = urlencode({"datetime_from": (observed_at - timedelta(hours=1)).isoformat(),
                       "datetime_to": (observed_at + timedelta(seconds=1)).isoformat(), "limit": 20})
    return averaging_minutes(request_results(f"/sensors/{station.sensor_id}/measurements?{query}", api_key), value, observed_at)
