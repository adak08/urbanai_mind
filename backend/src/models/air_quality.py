"""Air quality application logic."""

from dataclasses import dataclass
from datetime import datetime

@dataclass(frozen=True)
class Reading:
    value: float
    valid_at: datetime
    retrieved_at: datetime
    averaging_period_minutes: int | None = None
