"""Weather provider application logic."""

from typing import Annotated, Literal
from pydantic import BaseModel, Field, FiniteFloat

class CurrentUnits(BaseModel):
    time: Literal["unixtime"]
    interval: Literal["seconds"]
    temperature_2m: Literal["°C"]
    relative_humidity_2m: Literal["%"]
    precipitation: Literal["mm"]
    wind_speed_10m: Literal["km/h"]


class Conditions(BaseModel):
    time: Annotated[int, Field(gt=0, lt=4_102_444_800)]
    interval: Literal[900]
    temperature_2m: FiniteFloat | None
    relative_humidity_2m: Annotated[FiniteFloat, Field(ge=0, le=100)] | None
    precipitation: Annotated[FiniteFloat, Field(ge=0)] | None
    wind_speed_10m: Annotated[FiniteFloat, Field(ge=0)] | None


class ForecastResponse(BaseModel):
    latitude: Annotated[FiniteFloat, Field(ge=-90, le=90)]
    longitude: Annotated[FiniteFloat, Field(ge=-180, le=180)]
    utc_offset_seconds: Literal[0]
    current_units: CurrentUnits
    current: Conditions
