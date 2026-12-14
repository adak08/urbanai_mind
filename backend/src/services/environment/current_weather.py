"""Current weather application logic."""

from datetime import UTC, datetime, timedelta
from http.client import HTTPException as HTTPClientError
from threading import Lock
from time import monotonic
from fastapi import HTTPException

from backend.src.integrations.open_meteo import LATITUDE, LONGITUDE, WEATHER_URL, fetch_weather

REFRESH_SECONDS = 15 * 60


RETRY_SECONDS = 60


STALE_AFTER = timedelta(minutes=45)


def create_weather_reader():
    gate = Lock()
    sample = None
    next_attempt = 0.0
    refresh_failed = False

    def read(city_id: str):
        nonlocal sample, next_attempt, refresh_failed
        if city_id != "IN-CH":
            raise HTTPException(status_code=404, detail="Pilot city not found")

        with gate:
            if monotonic() >= next_attempt:
                try:
                    model = fetch_weather()
                    conditions = model.current
                    retrieved_at = datetime.now(UTC)
                    valid_at = datetime.fromtimestamp(conditions.time, UTC)
                    values = conditions.model_dump(exclude={"time", "interval"})
                    if (
                        valid_at > retrieved_at
                        or (sample and valid_at < sample["valid_at"])
                        or not any(value is not None for value in values.values())
                    ):
                        raise ValueError("Model timestamp or conditions are invalid.")
                    sample = {
                        "city_id": city_id,
                        "source": "Open-Meteo",
                        "source_url": WEATHER_URL,
                        "license": "CC BY 4.0",
                        "observation_kind": "current_weather_model_estimate",
                        "requested_location": {"latitude": LATITUDE, "longitude": LONGITUDE},
                        "grid_center": {"latitude": model.latitude, "longitude": model.longitude},
                        "valid_at": valid_at,
                        "retrieved_at": retrieved_at,
                        "interval_seconds": conditions.interval,
                        "values": values,
                        "units": model.current_units.model_dump(exclude={"time", "interval"}),
                    }
                    refresh_failed = False
                    next_attempt = monotonic() + REFRESH_SECONDS
                except (OSError, HTTPClientError, ValueError):
                    refresh_failed = True
                    next_attempt = monotonic() + RETRY_SECONDS

            if sample is None:
                raise HTTPException(status_code=503, detail="Current Chandigarh weather unavailable")
            is_stale = refresh_failed or datetime.now(UTC) - sample["valid_at"] >= STALE_AFTER
            return {**sample, "status": "stale" if is_stale else "current"}

    return read
