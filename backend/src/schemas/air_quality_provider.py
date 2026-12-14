"""Air quality provider application logic."""

from typing import Annotated, Literal
from pydantic import BaseModel, Field, FiniteFloat

class Concentrations(BaseModel):
    time: Annotated[list[int], Field(min_length=7, max_length=48)]
    pm2_5: list[Annotated[FiniteFloat, Field(ge=0)] | None]


class CamsPayload(BaseModel):
    latitude: Annotated[FiniteFloat, Field(ge=-90, le=90)]
    longitude: Annotated[FiniteFloat, Field(ge=-180, le=180)]
    utc_offset_seconds: Literal[0]
    hourly_units: dict[str, str]
    hourly: Concentrations
