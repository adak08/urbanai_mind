"""Copilot application logic."""

from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from backend.src.schemas.copilot_route import Route
from backend.src.schemas.copilot_tools import CellId, CityEvidence, IncidentFilters, MapAction, ToolExecution
from backend.src.schemas.government_documents import GovernmentCitation, GovernmentFilters, QuestionText
from backend.src.schemas.maintenance import ScenarioSummary

ModelStatus = Literal["not_requested", "unconfigured", "unavailable", "used", "rejected"]


class CopilotContext(GovernmentFilters):
    city_id: Literal["IN-CH"] = "IN-CH"
    selected_cell_id: CellId | None = None
    previous_cell_id: CellId | None = None
    conversation_id: UUID | None = None
    remember: bool = False
    alert_id: UUID | None = None
    report_id: UUID | None = None
    maintenance_incident_id: UUID | None = None
    incident_filters: IncidentFilters | None = None


class CopilotQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: QuestionText
    context: CopilotContext = Field(default_factory=CopilotContext)
    regenerate: bool = False


class ConversationTitle(BaseModel, extra="forbid"):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class CopilotSection(BaseModel):
    title: str
    answer: str
    evidence: list[GovernmentCitation] = Field(default_factory=list)
    city_evidence: list[CityEvidence] = Field(default_factory=list)


class CopilotAnswer(BaseModel):
    investigation_id: UUID
    status: Literal["answered", "insufficient_evidence", "unavailable"]
    route: Route
    answer_kind: Literal["general_model_knowledge", "cited_model_synthesis", "document_extract", "tool_evidence", "hybrid_evidence", "none"]
    model_status: ModelStatus
    answer: str
    evidence: list[GovernmentCitation]
    sections: list[CopilotSection] = Field(default_factory=list)
    limitations: list[str]
    tool: ToolExecution
    tools: list[ToolExecution] = Field(default_factory=list)
    map_actions: list[MapAction] = Field(default_factory=list)
    scenario: ScenarioSummary | None = None
    conversation_id: UUID | None = None
    history_retained: bool = True
