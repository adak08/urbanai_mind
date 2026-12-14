"""Open meteo application logic."""

from urllib.parse import urlencode
from urllib.request import urlopen
from backend.src.schemas.air_quality_provider import CamsPayload
from backend.src.schemas.weather_provider import ForecastResponse

LATITUDE = 30.7333


LONGITUDE = 76.7794


WEATHER_URL = "https://api.open-meteo.com/v1/forecast?" + urlencode({
    "latitude": LATITUDE,
    "longitude": LONGITUDE,
    "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
    "temperature_unit": "celsius",
    "wind_speed_unit": "kmh",
    "precipitation_unit": "mm",
    "timeformat": "unixtime",
    "timezone": "GMT",
    "forecast_days": 1,
})


def fetch_weather() -> ForecastResponse:
    with urlopen(WEATHER_URL, timeout=3) as response:
        return ForecastResponse.model_validate_json(response.read(16_384))


FORECAST_URL = "https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode({
    "latitude": LATITUDE, "longitude": LONGITUDE, "hourly": "pm2_5", "domains": "cams_global",
    "timeformat": "unixtime", "timezone": "GMT", "forecast_days": 2, "cell_selection": "nearest",
})


def fetch_cams() -> CamsPayload:
    with urlopen(FORECAST_URL, timeout=4) as response:
        return CamsPayload.model_validate_json(response.read(32768))
