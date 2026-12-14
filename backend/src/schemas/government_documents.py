"""Government documents application logic."""

from datetime import date
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

QuestionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


SourceKey = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,99}$")]


class GovernmentFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    financial_year: Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")] | None = None
    source_key: SourceKey | None = None
    publisher: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    source_version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None


class GovernmentQuestion(GovernmentFilters):
    question: QuestionText
    published_from: date | None = None
    published_through: date | None = None
    page: Annotated[int, Field(ge=1, le=2000)] | None = None


class GovernmentDocument(BaseModel):
    source_key: str
    title: str
    publisher: str
    version: str
    financial_year: str | None
    published_on: date | None
    url: str
    page_count: int
    indexed_pages: int


class GovernmentCitation(BaseModel):
    title: str
    publisher: str
    jurisdiction: Literal["IN-CH"]
    version: str
    financial_year: str | None
    published_on: date | None
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    page: Annotated[int, Field(gt=0)]
    url: str


class GovernmentAnswer(BaseModel):
    status: Literal["evidence_found", "insufficient_evidence"]
    method: Literal["lexical", "lexical_with_vector_rerank", "semantic"]
    answer: str
    citations: list[GovernmentCitation]
