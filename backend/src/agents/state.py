"""State application logic."""

from datetime import datetime
from typing import TypedDict
from uuid import UUID
from backend.src.schemas.model_replies import CitedReply, GeneralReply
from backend.src.agents.planning import SupervisorPlan
from backend.src.schemas.copilot_tools import CellId, MapAction, ToolExecution, ToolResult
from backend.src.schemas.government_documents import GovernmentAnswer, GovernmentQuestion
from backend.src.models.accounts import ReportAccount

from backend.src.schemas.copilot import CopilotAnswer, CopilotQuery, CopilotSection, ModelStatus

class CopilotState(TypedDict, total=False):
    investigation_id: UUID
    started_at: datetime
    session_digest: str | None
    completed_steps: list[str]
    tool_calls: int
    retry_count: int
    tool_budget_exhausted: bool
    skipped_tools: list[str]
    request: CopilotQuery
    account: ReportAccount | None
    previous_turn: dict
    citation_follow_up: bool
    view_command: tuple[str, MapAction] | None
    report_result: ToolResult
    plan: SupervisorPlan
    cell_id: CellId | None
    geo_result: ToolResult | None
    city_results: list[ToolResult]
    alert_report_scope: bool
    document_queries: list[tuple[str, GovernmentQuestion]]
    retrieval: list[tuple[str, GovernmentAnswer]]
    tool: ToolExecution
    verified: list[CopilotSection]
    reviewed_topics: list[str]
    generated: GeneralReply | CitedReply | None
    model_status: ModelStatus
    response: CopilotAnswer
