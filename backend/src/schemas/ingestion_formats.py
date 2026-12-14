"""Ingestion formats application logic."""

from pydantic import BaseModel, ConfigDict, Field

class Extraction(BaseModel, extra="forbid"):
    sheet: str | None = Field(None, max_length=100)
    header_row: int = Field(1, ge=0, le=200)
    pages: list[int] = Field(default_factory=list, max_length=20)
    table: int | None = Field(None, ge=1, le=100)
    ocr: bool = False


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_id: str = Field(max_length=160, min_length=1)
    label: str = Field(max_length=160, min_length=1)
    metric: str | None = Field(None, max_length=160)
    value: str | None = Field(None, max_length=160)
    unit: str | None = Field(None, max_length=160)
    status: str | None = Field(None, max_length=160)
    observed_on: str | None = Field(None, max_length=160)
    longitude: str | None = Field(None, max_length=160)
    latitude: str | None = Field(None, max_length=160)
    geometry: str | None = Field(None, max_length=160)


class MappingHint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mapping: Mapping | None = None
