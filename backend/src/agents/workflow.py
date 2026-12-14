"""Workflow application logic."""

import json
from datetime import UTC, datetime
from langgraph.graph import END, START, StateGraph
from langgraph.types import StreamWriter
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.schemas.model_replies import CopilotModel
from backend.src.agents.tools import Reader
from backend.src.services.reporting.embeddings import ReportEmbedder

from backend.src.agents.state import CopilotState
from backend.src.agents.telemetry import LOGGER

from backend.src.agents.nodes import create_copilot_nodes

from backend.src.repositories.agent_audit import (
    insert_investigation_audit,
)


def build_copilot_workflow(
    engine: Engine, embedder: ReportEmbedder | None = None, model: CopilotModel | None = None,
    *, weather: Reader | None = None, pm25: Reader | None = None,
    forecast: Reader | None = None,
):
    nodes = create_copilot_nodes(engine, embedder, model, weather=weather, pm25=pm25, forecast=forecast)

    def audit(state, started_at, answer=None, failed_step=None):
        if not isinstance(engine, Engine):
            return
        account = state.get("account")
        sources = ([{"sha256": item.sha256, "page": item.page} for item in answer.evidence] +
                   [{"kind": item.kind, "source_url": item.source_url, "valid_at": item.valid_at}
                    for section in answer.sections for item in section.city_evidence]) if answer else []
        try:
            with engine.begin() as connection:
                insert_investigation_audit(connection, {"id": state["investigation_id"], "started": started_at, "actor": account.id if account else None,
                       "session": state.get("session_digest"), "route": answer.route if answer else None,
                       "outcome": answer.status if answer else "failed", "step": failed_step,
                       "tools": json.dumps([item.model_dump(mode="json") for item in answer.tools] if answer else []),
                       "refs": json.dumps(sources, default=str)})
        except SQLAlchemyError:
            LOGGER.warning("Investigation audit unavailable for %s", state["investigation_id"])

    def observed_step(name, operation):
        def run(state: CopilotState, writer: StreamWriter):
            started = state.get("started_at") or datetime.now(UTC)
            active = name in ("supervisor", "verification") or (
                name == "geospatial" and bool(state["plan"].geo_tool)
            ) or (name == "urban_data" and bool(state["document_queries"] or state["plan"].city_tools or state.get("report_result")))
            if active:
                writer({"agent": name, "status": "running"})
            try:
                update = operation(state)
            except Exception:
                if active:
                    writer({"agent": name, "status": "failed"})
                audit(state, started, failed_step=name)
                raise
            if name == "supervisor":
                update["started_at"] = started
            update["completed_steps"] = [*state.get("completed_steps", []), name]
            if name == "verification":
                audit(state, started, answer=update["response"])
            if name != "generation":
                writer({"agent": name, "status": "complete" if active else "skipped"})
            return update
        return run

    workflow = StateGraph(CopilotState)
    for name, operation in nodes.items():
        workflow.add_node(name, observed_step(name, operation))
    workflow.add_edge(START, "supervisor")
    workflow.add_edge("supervisor", "geospatial")
    workflow.add_edge("geospatial", "urban_data")
    workflow.add_edge("urban_data", "generation")
    workflow.add_edge("generation", "verification")
    workflow.add_edge("verification", END)
    return workflow.compile()
