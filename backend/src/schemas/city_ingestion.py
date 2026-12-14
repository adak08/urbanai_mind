"""City ingestion application logic."""

from datetime import date
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, field_validator
from backend.src.schemas.ingestion_formats import Mapping

Category = Literal["demographics", "roads", "footpaths", "drainage", "water_quality", "projects"]


Format = Literal["csv", "xlsx", "json", "pdf"]


class Source(BaseModel, extra="forbid", str_strip_whitespace=True):
    source_key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    category: Category
    title: str = Field(min_length=1, max_length=220)
    publisher: str = Field(min_length=1, max_length=160)
    source_url: str = Field(max_length=400)
    rights: str = Field(min_length=1, max_length=240)
    coverage: str = Field(min_length=1, max_length=300)
    observed_on: date | None = None
    refresh_days: int = Field(0, ge=0, le=3650)

    @field_validator("source_url")
    @classmethod
    def public_source_url(cls, value):
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or "\\" in value
                or any(ord(char) <= 32 for char in value)):
            raise ValueError("An HTTPS source URL without credentials is required.")
        return value


class Review(BaseModel, extra="forbid", str_strip_whitespace=True):
    mapping: Mapping
    note: str = Field(min_length=4, max_length=500)
    approved: Literal[True]


class Rejection(BaseModel, extra="forbid", str_strip_whitespace=True):
    note: str = Field(min_length=4, max_length=500)
