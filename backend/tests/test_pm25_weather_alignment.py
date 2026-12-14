from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from backend.src.integrations.openaq import PM25_UNIT, averaging_minutes
from backend.src.models.stations import STATIONS
from backend.src.services.monitoring.checks import station_day_comparison
from scripts.pm25_weather_archive import VARIABLES, verified_rows
from scripts.train_pm25_forecast import records


def test_weather_matches_completed_hour_and_target():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    hour = timedelta(hours=1)
    station = STATIONS[0]
    names = {name + "_previous_day1": unit for name, unit in VARIABLES.items()}
    payload = {"latitude": station.latitude, "longitude": station.longitude, "utc_offset_seconds": 0,
               "hourly_units": {"time": "iso8601", **names},
               "hourly": {"time": [(start + n * hour).isoformat() for n in range(48)],
                          **{name: list(range(48)) for name in names}}}
    weather = verified_rows(payload, station, date(2026, 1, 1), date(2026, 1, 2))
    pm = [SimpleNamespace(at=start + n * hour, value=n) for n in range(40)]
    origin, features, target = records(pm, weather)[0]
    assert origin == start + 25 * hour
    assert features[0] == 24 and target == 30
    assert features[-4:] == [31, 31, 31, 31]
    payload["hourly"]["time"][1] = payload["hourly"]["time"][0]
    with pytest.raises(ValueError, match="duplicate"):
        verified_rows(payload, station, date(2026, 1, 1), date(2026, 1, 2))


def test_sensor_period_requires_exact_reading_and_unambiguous_duration():
    end = datetime(2026, 1, 1, 6, tzinfo=UTC)

    def measured(minutes):
        return {"parameter": {"name": "pm25", "units": PM25_UNIT}, "value": 42,
                "period": {"datetimeFrom": {"utc": (end - timedelta(minutes=minutes)).isoformat()},
                           "datetimeTo": {"utc": end.isoformat()}}}

    assert averaging_minutes([measured(15)], 42, end) == 15
    assert averaging_minutes([measured(15)], 41, end) is None
    assert averaging_minutes([measured(15), measured(60)], 42, end) is None


def test_cpcb_comparison_requires_complete_consecutive_day():
    end = datetime(2026, 1, 1, 6, tzinfo=UTC)
    samples = [SimpleNamespace(observed_at=end - timedelta(minutes=15 * offset), value=61)
               for offset in reversed(range(96))]
    assert station_day_comparison(samples, end)["above_reference"] is True
    assert station_day_comparison(samples[:-1], end) is None
    assert station_day_comparison(samples[:-1] + samples[-2:-1], end) is None
