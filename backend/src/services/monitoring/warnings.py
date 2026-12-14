"""Warnings application logic."""

from math import isfinite
from statistics import mean, stdev
from uuid import UUID

from backend.src.repositories.early_warnings import load_warning

def anomaly_score(value: float, comparable: list[float]) -> float | None:
    if len(comparable) < 12 or not all(isfinite(item) and item >= 0 for item in (*comparable, value)):
        return None
    deviation = stdev(comparable)
    if deviation == 0:
        return None
    return (value - mean(comparable)) / deviation


def visible_warning(connection, alert_id: UUID, *, official: bool):
    warning = load_warning(connection, alert_id)
    return warning if warning and (official or warning.category == "station_pm25_anomaly") else None
