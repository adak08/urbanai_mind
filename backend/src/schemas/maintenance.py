"""Maintenance application logic."""

from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

MaintenanceStatus = Literal["assigned", "in_progress", "resolution_pending", "closed", "reopened"]


Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$")]


Cell = Annotated[str, StringConstraints(pattern=r"^8[89][0-9a-f]{13}$")]


class ScenarioInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_ids: Annotated[list[UUID], Field(max_length=25)] = Field(default_factory=list)
    top_k: Annotated[int, Field(ge=1, le=25)] | None = None
    cell_id: Cell | None = None

    @model_validator(mode="after")
    def validate_selection(self):
        if bool(self.incident_ids) == (self.top_k is not None):
            raise ValueError("Choose incident IDs or a priority count.")
        if len(self.incident_ids) != len(set(self.incident_ids)):
            raise ValueError("Incident IDs must be distinct.")
        return self


class ScenarioSummary(BaseModel):
    scenario_id: UUID
    snapshot_at: AwareDatetime
    kind: Literal["hypothetical"]
    selected_incident_ids: list[UUID]
    baseline_count: int
    selected_count: int
    remaining_count: int
    reduction_percent: float | None
    affected_cells: list[Cell]
    assumption: str
    coverage: str


class ApproveTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: UUID
    assigned_to: UUID | None = None
    reason: Note
    human_approved: Literal[True]


class TransitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[int, Field(ge=1)]
    status: MaintenanceStatus
    reason: Note
    evidence: Note | None = None


class CitizenFeedback(BaseModel, extra="forbid"):
    closure_version: Annotated[int, Field(ge=1)]
    outcome: Literal["resolved", "still_present"]
    note: Note


class FeedbackReview(BaseModel, extra="forbid"):
    decision: Literal["reviewed", "reopened"]
    note: Note
    evidence: Note | None = None
