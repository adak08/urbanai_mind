"""Collect audited, 24-hour-lead weather forecasts for offline station model research."""

import argparse
import json
import math
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from backend.src.models.stations import STATIONS


SOURCE = "https://previous-runs-api.open-meteo.com/v1/forecast"
VARIABLES = {"temperature_2m": "°C", "relative_humidity_2m": "%", "wind_speed_10m": "km/h", "precipitation": "mm"}
WEATHER_FEATURES = tuple(f"target_{name}_lead24" for name in VARIABLES)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
MAX_BYTES = 2_000_000


def archive_url(station, start, end):
    return SOURCE + "?" + urlencode({
        "latitude": station.latitude, "longitude": station.longitude, "start_date": start, "end_date": end,
        "hourly": ",".join(f"{name}_previous_day1" for name in VARIABLES), "models": "gfs_seamless", "timezone": "GMT",
    })


def verified_rows(payload, station, start, end):
    if (payload["utc_offset_seconds"] != 0 or abs(payload["latitude"] - station.latitude) > .3
            or abs(payload["longitude"] - station.longitude) > .3):
        raise ValueError("Unexpected archive grid or timezone")
    rows, units = payload["hourly"], payload["hourly_units"]
    names = [name + "_previous_day1" for name in VARIABLES]
    if units["time"] != "iso8601" or any(units[key] != unit for key, unit in zip(names, VARIABLES.values(), strict=True)):
        raise ValueError("Unexpected archived weather units")
    start_at = datetime.combine(start, time(), UTC)
    expected = (end - start).days * 24 + 24
    result = {}
    for index, (stamp, temperature, humidity, wind, rain) in enumerate(zip(
        rows["time"], *(rows[name] for name in names), strict=True
    )):
        parsed = datetime.fromisoformat(stamp)
        if parsed.utcoffset() not in (None, timedelta()):
            raise ValueError("Archived timestamps must use UTC")
        at = parsed.replace(tzinfo=UTC)
        if index >= expected or at != start_at + index * HOUR:
            raise ValueError("Archive contains a missing, duplicate or misaligned hour")
        values = (temperature, humidity, wind, rain)
        if all(type(value) in (float, int) and math.isfinite(value) for value in values):
            if not (-90 <= temperature <= 65 and 0 <= humidity <= 100 and wind >= 0 and rain >= 0):
                raise ValueError("Archive contains an invalid weather value")
            result[at] = values
    if len(rows["time"]) != expected:
        raise ValueError("Archive does not cover the requested UTC dates")
    return result


def load_archive(directory, station):
    weather, sources = {}, []
    for path in sorted(directory.glob(f"{station.location_id}_*.json")):
        _, start, end = path.stem.split("_")
        start, end = date.fromisoformat(start), date.fromisoformat(end)
        raw = path.read_bytes()
        rows = verified_rows(json.loads(raw), station, start, end)
        if weather.keys() & rows.keys():
            raise ValueError("Overlapping weather snapshots")
        weather.update(rows)
        sources.append({"url": archive_url(station, start, end), "sha256": sha256(raw).hexdigest(),
                        "retrieved_at": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()})
    return weather, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--chunk-days", type=int, choices=range(1, 91), default=30, metavar="1–90")
    parser.add_argument("--station", type=int, choices=[station.location_id for station in STATIONS])
    args = parser.parse_args()
    if not args.start <= args.through < datetime.now(UTC).date():
        parser.error("Choose completed UTC dates")
    args.directory.mkdir(parents=True, exist_ok=True)
    for station in STATIONS:
        if args.station is not None and station.location_id != args.station:
            continue
        covered = {}
        for existing in args.directory.glob(f"{station.location_id}_*.json"):
            _, first, last = existing.stem.split("_")
            first, last = date.fromisoformat(first), date.fromisoformat(last)
            for offset in range((last - first).days + 1):
                covered[first + timedelta(days=offset)] = last
        start = args.start
        while start <= args.through:
            if start in covered:
                start = covered[start] + DAY
                continue
            end = min(start + timedelta(days=args.chunk_days - 1), args.through,
                      min((day - DAY for day in covered if day > start), default=args.through))
            path = args.directory / f"{station.location_id}_{start}_{end}.json"
            if not path.exists():
                for attempt in range(2):
                    try:
                        with urlopen(archive_url(station, start, end), timeout=30) as response:
                            raw = response.read(MAX_BYTES + 1)
                        break
                    except (TimeoutError, IncompleteRead):
                        if attempt:
                            raise
                if len(raw) > MAX_BYTES:
                    raise ValueError("Archived response exceeds the size limit")
                verified_rows(json.loads(raw), station, start, end)
                with path.open("xb") as stream:
                    stream.write(raw)
            start = end + DAY
        weather, sources = load_archive(args.directory, station)
        print(json.dumps({"station": station.location_id, "matched_weather_hours": len(weather), "snapshots": len(sources)}))


if __name__ == "__main__":
    main()
