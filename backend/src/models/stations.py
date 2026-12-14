"""Stations application logic."""

from dataclasses import dataclass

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
