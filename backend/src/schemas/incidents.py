"""Incidents application logic."""

from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Version = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]


class IncidentDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["create", "link", "unlink"]
    expected_version: Version
    candidate_id: UUID | None = None
    expected_candidate_version: Version | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Reason contains an invalid character.")
        return value

    @model_validator(mode="after")
    def validate_candidate(self):
        if self.action == "link" and (self.candidate_id is None or self.expected_candidate_version is None):
            raise ValueError("Linking requires a candidate and its version.")
        if self.action != "link" and (self.candidate_id is not None or self.expected_candidate_version is not None):
            raise ValueError("This decision applies to the selected report only.")
        return self


class IncidentEvent(BaseModel):
    request_id: UUID
    report_id: UUID
    candidate_id: UUID | None
    official_id: UUID
    action: Literal["create", "link", "unlink"]
    reason: str
    previous_incident_id: UUID | None
    previous_candidate_incident_id: UUID | None
    incident_id: UUID | None
    occurred_at: AwareDatetime
