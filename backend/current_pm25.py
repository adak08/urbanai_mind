from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPException as HTTPClientError
from threading import Lock
from time import monotonic

from fastapi import APIRouter, HTTPException, Response

from backend.openaq import PM25_UNIT, STALE_AFTER, STATIONS, fetch_averaging_minutes, fetch_latest


REFRESH_SECONDS = 10 * 60


@dataclass(frozen=True)
class Reading:
    value: float
    valid_at: datetime
    retrieved_at: datetime
    averaging_period_minutes: int | None = None


def create_pm25_reader(api_key: str, *, verify_period: bool = False):
    gate = Lock()
    readings: dict[int, Reading] = {}
    failed: set[int] = set()
    next_attempt = 0.0

    def read(city_id: str):
        nonlocal next_attempt
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        stations = []
        with gate:
            if api_key and monotonic() >= next_attempt:
                for station in STATIONS:
                    location_id = station.location_id
                    try:
                        _, value, timestamp = fetch_latest(station, api_key)
                        previous = readings.get(location_id)
                        if value is None or timestamp is None or (previous and timestamp < previous.valid_at):
                            failed.add(location_id)
                            continue
                        period = None
                        if verify_period:
                            if previous and previous.valid_at == timestamp and previous.value == value:
                                period = previous.averaging_period_minutes
                            if period is None:
                                try:
                                    period = fetch_averaging_minutes(station, api_key, value, timestamp)
                                except (OSError, HTTPClientError, KeyError, TypeError, ValueError, OverflowError):
                                    pass
                        readings[location_id] = Reading(value, timestamp, datetime.now(UTC), period)
                        failed.discard(location_id)
                    except (OSError, HTTPClientError, KeyError, TypeError, ValueError, OverflowError):
                        failed.add(location_id)
                next_attempt = monotonic() + REFRESH_SECONDS

            now = datetime.now(UTC)
            for station in STATIONS:
                reading = readings.get(station.location_id)
                status = "unavailable"
                if reading is not None:
                    stale = station.location_id in failed or now - reading.valid_at >= STALE_AFTER
                    status = "stale" if stale else "recent"
                stations.append({
                    "name": station.name,
                    "location_id": station.location_id,
                    "sensor_id": station.sensor_id,
                    "latitude": station.latitude,
                    "longitude": station.longitude,
                    "source_url": f"https://explore.openaq.org/locations/{station.location_id}",
                    "status": status,
                    "concentration_ug_m3": reading.value if reading else None,
                    "valid_at": reading.valid_at if reading else None,
                    "retrieved_at": reading.retrieved_at if reading else None,
                    "averaging_period_minutes": reading.averaging_period_minutes if reading else None,
                })
        return {
            "city_id": city_id,
            "observation_kind": "station_measurement",
            "source": "CPCC / CPCB, via OpenAQ",
            "unit": PM25_UNIT,
            "averaging_period_minutes": None,
            "stale_after_minutes": int(STALE_AFTER.total_seconds() / 60),
            "stations": stations,
        }

    return read


def create_current_pm25_router(api_key: str, read=None) -> APIRouter:
    router = APIRouter()
    read = read or create_pm25_reader(api_key)

    @router.get("/api/cities/{city_id}/pm25-current")
    def get_current_pm25(city_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return read(city_id)

    return router
