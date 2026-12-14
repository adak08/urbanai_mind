"""Government admin application logic."""

from datetime import date
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, field_validator
from backend.src.schemas.government_documents import SourceKey
from backend.src.utils.document_urls import is_official_pdf_url

MetadataText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250, pattern=r"^[^\x00]+$")]


class PdfUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: SourceKey
    title: MetadataText
    publisher: MetadataText
    source_version: MetadataText
    source_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)]
    financial_year: Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")] | None = None
    published_on: date | None = None
    reviewed: StrictBool
    ocr: StrictBool = False

    @field_validator("reviewed")
    @classmethod
    def confirm_review(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Confirm that you reviewed the official source.")
        return value

    @field_validator("source_url")
    @classmethod
    def official_source(cls, value: str) -> str:
        if not is_official_pdf_url(value):
            raise ValueError("Provide an official HTTPS PDF link.")
        return value


class Visibility(BaseModel):
    model_config = ConfigDict(extra="forbid")
    published: StrictBool


class AdminDocument(BaseModel):
    source_key: str
    title: str
    source_url: str
    page_count: int
    published: bool
