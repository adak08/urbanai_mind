"""Model replies application logic."""

from typing import Annotated, Literal, Protocol
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

AnswerText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1800)]


class GeneralReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["answered", "clarification_required"]
    answer: AnswerText


class CitedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: AnswerText
    translation: AnswerText | None = None
    evidence_ids: Annotated[list[Annotated[int, Field(strict=True, ge=1, le=3)]], Field(min_length=1, max_length=3)]


class CitedReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: Annotated[list[CitedClaim], Field(max_length=3)]


class CopilotModel(Protocol):
    def general(self, question: str) -> GeneralReply: ...

    def synthesize(self, question: str, passages: list[dict]) -> CitedReply: ...
