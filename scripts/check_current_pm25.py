"""Check the latest OpenAQ concentrations for the two audited Chandigarh sensors."""

import os
import sys
from datetime import timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.src.models.stations import STATIONS
from backend.src.integrations.openaq import fetch_latest


IST = timezone(timedelta(hours=5, minutes=30))


def main() -> int:
    api_key = os.environ.get("OPENAQ_API_KEY", "").strip()
    if not api_key:
        print("Set OPENAQ_API_KEY in this PowerShell session before checking the OpenAQ v3 feed.")
        return 2

    all_recent = True
    for station in STATIONS:
        label = f"Chandigarh OpenAQ location {station.location_id}, sensor {station.sensor_id}"
        try:
            status, value, timestamp = fetch_latest(station, api_key)
        except HTTPError as error:
            print(f"{label}: OpenAQ HTTP {error.code}.")
            all_recent = False
            if error.code in (401, 403, 429):
                break
            continue
        except (URLError, TimeoutError):
            print(f"{label}: OpenAQ connection unavailable.")
            all_recent = False
            continue
        except (KeyError, TypeError, ValueError, OverflowError):
            print(f"{label}: OpenAQ response failed validation.")
            all_recent = False
            continue

        if timestamp is None:
            print(f"{label}: unavailable.")
        else:
            print(f"{label}: {status}, {value} micrograms/m3 at {timestamp.astimezone(IST).isoformat()} (IST).")
        all_recent &= status == "recent"
    return 0 if all_recent else 1


if __name__ == "__main__":
    raise SystemExit(main())
