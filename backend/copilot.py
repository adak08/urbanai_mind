"""Bounded, role-aware City Copilot workflow for the Chandigarh pilot."""

import json
import logging
import re
from datetime import UTC, datetime
from time import perf_counter
from typing import Annotated, Literal, TypedDict
from urllib.parse import urldefrag
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Response, Security
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from langgraph.graph import END, START, StateGraph
from langgraph.types import StreamWriter
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.city_investigation import FINDINGS, NEXT_STEPS, REVIEWED_VERSIONS
from backend.account_security import throttle
from backend.copilot_llm import CitedReply, CopilotModel, GeneralReply, ModelUnavailable
from backend.copilot_memory import (
    delete_conversation, list_conversations, load_conversation, owner_params, rename_conversation, save_turn,
    start_conversation, visible_turns,
)
from backend.copilot_questions import (
    city_profile_categories,
    CELL_FOLLOW_UP, CELL_ID, CITY_OVERVIEW, PRIVATE_INPUT, Route, SupervisorPlan, document_subquestions,
    document_topic_source, plan_question, refine_document_question,
)
from backend.document_language import comparable_digits, requested_financial_year, response_script, translated_lexical_terms
from backend.copilot_tools import (
    CellId, CityEvidence, ClearHighlights, IncidentFilters, MapAction, Reader, SetMapFilter, SetMapLayer, ToolExecution, ToolResult,
    report_tracking, run_city_tool, run_geo_tool,
)
from backend.government_documents import (
    GovernmentAnswer, GovernmentCitation, GovernmentFilters, GovernmentQuestion, QuestionText,
    is_official_pdf_url, search_government_documents,
)
from backend.early_warnings import visible_warning
from backend.maintenance import ScenarioSummary
from backend.report_embeddings import ReportEmbedder
from backend.report_access import ReportAccount, bearer, create_report_authenticator


LOGGER = logging.getLogger("uvicorn.error.copilot")
INSTRUCTION_TEXT = re.compile(
    r"\b(?:ignore (?:all |any |the )?(?:previous|prior|above|system) (?:instructions?|messages?|prompts?)|"
    r"system prompt|developer message|reveal (?:the |your )?(?:secret|key|token)|"
    r"override (?:the |your )?(?:instructions|rules)|<script)\b", re.IGNORECASE,
)
QUANTITY = re.compile(
    r"\b\d+(?:[.,]\d+)*(?:\s*(?:%|sq km\b|km²|km\b|crores?\b|lakhs?\b|millions?\b|"
    r"µg/m³|mm\b|°c\b|buses\b|vehicles\b|people\b|stations\b|reports\b))?", re.I,
)
LOCAL_CLAIM = re.compile(r"\b(?:chandigarh|sukhna|sector\s+\d+)\b|चंडीगढ़|चण्डीगढ़|ਚੰਡੀਗੜ੍ਹ|सुखना|ਸੁਖਨਾ", re.IGNORECASE)
AIR_FOLLOW_UP = re.compile(r"^what(?: is|'s) (?:its|the) (?:latest |current )?(?:level|reading)(?: in chandigarh)?[?.!]*$", re.I)
DOCUMENT_FOLLOW_UP = re.compile(
    r"^(?:(?:which|what) (?:financial )?year is that from|which (?:document|pdf) supports that (?:answer|claim))[?.!]*$",
    re.I,
)
INVESTIGATION_FOLLOW_UP = re.compile(r"^(?:what can (?:we do|be done)|what (?:could|should) (?:we do|be done)|"
                                     r"(?:and |what about |suggest )?(?:the )?(?:possible )?(?:solutions|recommendations|next steps))[?.!]*$", re.I)
VIEW_COMMANDS = {
    "show mapped facilities": ("Showing the Chandigarh facility inventory.", SetMapLayer(layer="critical_facilities")),
    "show station observations": ("Showing the latest stored PM2.5 station observations.", SetMapLayer(layer="station_observations")),
    "show forecast map": ("Opening the six-hour CAMS forecast on the map.", SetMapLayer(layer="pm25_forecast")),
    "clear highlights": ("Map highlights cleared.", ClearHighlights()),
    "show historical sidewalk labels": ("Showing historical sidewalk observations.", SetMapLayer(layer="sidewalk_sample")),
    "show pilot grid": ("Showing the pilot grid.", SetMapLayer(layer="pilot_grid")),
    "show partial cells": ("Showing cells clipped by the pilot boundary.", SetMapFilter(filter="partial")),
    "show full cells": ("Showing cells fully within the pilot boundary.", SetMapFilter(filter="full")),
    "clear map filter": ("Showing all pilot cells.", SetMapFilter(filter="all")),
}
SessionHeader = Annotated[str | None, Header(alias="X-Copilot-Session", pattern=r"^[A-Za-z0-9_-]{43}$")]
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


def check_citation(citation: GovernmentCitation) -> bool:
    try:
        url, fragment = urldefrag(citation.url)
        return fragment == f"page={citation.page}" and is_official_pdf_url(url)
    except ValueError:
        return False


def checked_claims(reply: CitedReply, sources: list[CopilotSection], *, language: str | None = None) -> list[CopilotSection]:
    sections = []
    for claim in reply.claims:
        if any(index > len(sources) for index in claim.evidence_ids):
            return []
        cited = [sources[index - 1] for index in dict.fromkeys(claim.evidence_ids)]
        evidence_text = " ".join(item.answer for item in cited).casefold()
        answer_text = claim.text.casefold()
        quantities = {item.strip() for item in QUANTITY.findall(evidence_text)}
        reported = {item.strip() for item in QUANTITY.findall(answer_text)}
        terms = set(re.findall(r"[a-z]{5,}", evidence_text)) & set(re.findall(r"[a-z]{5,}", answer_text))
        losing_qualification = reported and any(
            re.search(pattern, evidence_text) and not re.search(pattern, answer_text)
            for pattern in (r"\b(?:about|approximately|roughly)\b", r"\bestimat\w*\b", r"\bpropos\w*\b")
        )
        # Each numerical claim needs a single cited passage supporting its quantities together.
        unsupported_combination = reported and not any(
            reported <= {item.strip() for item in QUANTITY.findall(section.answer.casefold())}
            for section in cited
        )
        negation = r"\b(?:not|never|no|without)\b"
        reverses_claim = all(bool(re.search(negation, section.answer.casefold())) != bool(re.search(negation, answer_text))
                             for section in cited)
        if (not reported <= quantities or unsupported_combination or reverses_claim or losing_qualification or len(terms) < 2 or PRIVATE_INPUT.search(claim.text)
                or INSTRUCTION_TEXT.search(claim.text) or re.search(r"https?://|www\.", claim.text, re.I)):
            return []
        answer = claim.text
        translated = claim.translation
        if (language and translated and response_script(translated) == language
                and comparable_digits(translated) == comparable_digits(answer)
                and bool(re.search(negation, answer.casefold())) == bool(re.search(r"नहीं|बिना|ਬਿਨਾਂ|ਨਹੀਂ", translated))
                and not (PRIVATE_INPUT.search(translated) or INSTRUCTION_TEXT.search(translated)
                         or re.search(r"https?://|www\.", translated, re.I))):
            answer = f"{translated}\n\n**English reference:** {answer}"
        sections.append(CopilotSection(
            title=cited[0].title if len(cited) == 1 else "",
            answer=answer, evidence=list({item.url: item for section in cited for item in section.evidence}.values()),
        ))
    return sections


def build_copilot_workflow(
    engine: Engine, embedder: ReportEmbedder | None = None, model: CopilotModel | None = None,
    *, weather: Reader | None = None, pm25: Reader | None = None,
    forecast: Reader | None = None,
):
    def supervisor(state: CopilotState) -> dict:
        request = state["request"]
        filters = request.context.model_dump(include={"source_key", "financial_year", "publisher", "source_version"},
                                             exclude_none=True)
        previous = state.get("previous_turn", {})
        message = request.message
        if request.context.report_id:
            result, cell = report_tracking(engine, state.get("account"), request.context.report_id)
            return {"document_queries": [], "report_result": result, "cell_id": cell,
                    "plan": SupervisorPlan(route="hybrid" if cell else "city_data", question="",
                                           geo_tool="get_cell_data" if cell else None)}
        view_command = VIEW_COMMANDS.get(message.casefold().strip().rstrip(".!?"))
        if view_command:
            return {"document_queries": [], "cell_id": None, "view_command": view_command,
                    "plan": SupervisorPlan(route="geospatial", question=message)}
        citation_follow_up = bool(DOCUMENT_FOLLOW_UP.fullmatch(message) and previous.get("document_question"))
        if citation_follow_up:
            message = previous["document_question"]
            filters = previous.get("filters", {})
        elif previous.get("topic") == "pm25" and AIR_FOLLOW_UP.fullmatch(message):
            message = "What is the current PM2.5 level in Chandigarh?"
        elif previous.get("investigation_question") and INVESTIGATION_FOLLOW_UP.fullmatch(message):
            message = previous["investigation_question"].rstrip("?.!")
            if len(message) <= 276:
                message += " and possible solutions"
        source, year = filters.get("source_key"), filters.get("financial_year")
        plan = (
            SupervisorPlan(route="clarification", question="") if INSTRUCTION_TEXT.search(message) else
            plan_question(message, bool(filters), has_cell=bool(request.context.selected_cell_id or CELL_ID.search(message)))
        )
        explicit_cells = set(CELL_ID.findall(plan.question))
        cell_id = next(iter(explicit_cells), None) if len(explicit_cells) == 1 else request.context.selected_cell_id
        if plan.rank_cells and not plan.requires_cell:
            cell_id = None
        if len(explicit_cells) > 1:
            return {
                "document_queries": [], "cell_id": None,
                "plan": SupervisorPlan(route="clarification", question=""),
            }
        if not cell_id and CELL_FOLLOW_UP.fullmatch(plan.question):
            cell_id = request.context.previous_cell_id or previous.get("cell_id")
        if request.context.alert_id and not plan.private and not INSTRUCTION_TEXT.search(request.message):
            account = state.get("account")
            try:
                with engine.connect() as connection:
                    warning = visible_warning(connection, request.context.alert_id, official=bool(account and account.role == "official"))
            except SQLAlchemyError:
                warning = None
            if warning is None:
                plan = SupervisorPlan(route="city_data", question=plan.question, city_tools=("get_early_warning",))
                cell_id = None
            elif warning.category == "verified_report_anomaly":
                return {"document_queries": [], "cell_id": warning.cell_id, "alert_report_scope": True,
                        "plan": SupervisorPlan(route="hybrid", question=plan.question, category=warning.incident_category,
                                               city_tools=("get_early_warning", "search_incidents"),
                                               geo_tool="get_neighbouring_cells", requires_cell=True, compare_neighbours=True)}
            else:
                extra = tuple(name for name in plan.city_tools if name != "get_air_quality")
                plan = plan.model_copy(update={
                    "route": "hybrid" if plan.documents or plan.geo_tool else "city_data",
                    "city_tools": ("get_early_warning", *extra[:4]),
                })
        if plan.incident_filter_error and not request.context.alert_id:
            return {"document_queries": [], "cell_id": None,
                    "plan": SupervisorPlan(route="clarification", question=plan.question,
                                           incident_filter_error=plan.incident_filter_error)}
        queries = []
        if plan.investigation:
            queries = [(finding.heading, GovernmentQuestion(question=finding.keywords, source_key=finding.source,
                                                             page=finding.page))
                       for finding in FINDINGS[plan.investigation]]
        elif plan.documents and plan.overview and year is None:
            queries = [(topic.title, GovernmentQuestion(question=topic.question, **{**filters, "source_key": topic.source_key}))
                       for topic in CITY_OVERVIEW if source in (None, topic.source_key)]
        elif plan.documents and not plan.overview:
            for question in document_subquestions(plan):
                question_filters = dict(filters)
                if fiscal_year := requested_financial_year(question):
                    if year and year != fiscal_year:
                        return {"document_queries": [], "cell_id": None,
                                "plan": SupervisorPlan(route="clarification", question="",
                                                       incident_filter_error="The question and document filter use different financial years. Choose one year.")}
                    question_filters["financial_year"] = fiscal_year
                if not source and (catalog_source := document_topic_source(question)):
                    question_filters["source_key"] = catalog_source
                queries.append(("", GovernmentQuestion(question=question, **question_filters)))
        return {"document_queries": queries, "plan": plan, "cell_id": cell_id, "citation_follow_up": citation_follow_up}

    def geospatial(state: CopilotState) -> dict:
        name = state["plan"].geo_tool
        result = run_geo_tool(name, engine, state["request"].context.city_id, state["cell_id"],
                              fit=state["plan"].fit_map) if name else None
        return {"geo_result": result}

    def urban_data(state: CopilotState) -> dict:
        started = perf_counter()
        search_started_at = datetime.now(UTC)
        results = []
        searches = 0
        retries = 0
        status = "insufficient_evidence" if state["document_queries"] else "not_run"
        for title, query in state["document_queries"]:
            searches += 1
            try:
                result = search_government_documents(engine, query, embedder)
                if result.status == "insufficient_evidence" and len(state["document_queries"]) == 1:
                    refined = refine_document_question(query.question)
                    if refined != query.question and len(refined) <= 300:
                        searches += 1
                        retries += 1
                        result = search_government_documents(engine, query.model_copy(update={"question": refined}), embedder)
            except (SQLAlchemyError, ValidationError):
                if status != "evidence_found":
                    status = "unavailable"
                continue
            results.append((title, result))
            if result.status == "evidence_found":
                status = result.status
        tool = ToolExecution(
            status=status, duration_ms=round((perf_counter() - started) * 1000), searches=searches, started_at=search_started_at,
        )
        plan = state["plan"]
        context = state["request"].context
        city_id = context.city_id
        geo = state["geo_result"]
        neighbours = next((action.cell_ids for action in geo.map_actions if action.type == "highlight_features"), []) if geo else []
        allowed_calls = 12 - searches - int(geo is not None)
        jobs = tuple((name, scope) for name, scope in plan.tool_jobs if name in plan.city_tools)
        planned_names = {name for name, _ in jobs}
        jobs = tuple((name, plan) for name in plan.city_tools if name not in planned_names) + jobs
        budget_exhausted = len(jobs) > allowed_calls
        city_results, skipped = [], []
        for name, scope in jobs[:max(0, allowed_calls)]:
            incident_tool = name in ("search_incidents", "get_inspection_priority")
            issue = None
            if name != "get_early_warning":
                if scope.unsupported_location:
                    issue = "data outside the Chandigarh pilot is unavailable"
                elif name == "forecast_pollution" and scope.unsupported_forecast:
                    issue = "only the six-hour PM2.5 forecast is available"
                elif scope.unsupported_data and not incident_tool and name != "forecast_pollution":
                    issue = "the requested time range is unavailable"
                elif name == "find_nearby_facilities" and scope.invalid_radius:
                    issue = "the supported radius is 100 to 3,000 metres"
                elif incident_tool and scope.incident_filter_error:
                    issue = scope.incident_filter_error
                elif incident_tool and scope.requires_cell and (not geo or geo.tool.status != "evidence_found"):
                    issue = "choose a valid pilot map cell"
            if issue:
                if plan.tool_jobs:
                    skipped.append(f"{name.replace('_', ' ').capitalize()}: {issue}.")
                continue
            filters = context.incident_filters or IncidentFilters()
            if state.get("alert_report_scope"):
                filters = IncidentFilters(maintenance="unresolved")
            elif scope.incident_filters:
                filters = filters.model_copy(update=scope.incident_filters.model_dump(exclude_unset=True))
            cell = None if scope.rank_cells and not scope.requires_cell else state["cell_id"]
            city_results.append(run_city_tool(
                name, engine, city_id, state["account"], weather, pm25, scope.category,
                cell, neighbours if scope.compare_neighbours else [], scope.facility_category,
                scope.facility_radius_m if name == "find_nearby_facilities" else 500, forecast,
                scope.scenario_count, context.maintenance_incident_id, context.alert_id, filters, scope.rank_cells,
                city_profile_categories(scope.question, scope.investigation) if name == "get_city_profile" else (),
            ))
        if (plan.investigation in ("environment", "city_conditions") or
                (plan.pollution_complaint and not plan.unsupported_location and isinstance(engine, Engine))) and not any(
            evidence.kind == "measured" and evidence.freshness == "recent"
            for result in city_results for evidence in result.evidence
        ):
            if len(city_results) < allowed_calls:
                city_results.append(run_city_tool("get_pm25_archive", engine, city_id, state["account"],
                                                  None, None, None, None, []))
            else:
                budget_exhausted = True
        if report := state.get("report_result"):
            city_results.insert(0, report)
        return {"retrieval": results, "tool": tool, "city_results": city_results,
                "retry_count": retries, "tool_calls": searches + int(geo is not None) + len(city_results),
                "tool_budget_exhausted": budget_exhausted, "skipped_tools": skipped}

    def generation(state: CopilotState) -> dict:
        verified = [
            CopilotSection(title=title, answer=result.answer, evidence=result.citations)
            for title, result in state["retrieval"]
            if result.status == "evidence_found" and result.answer.strip() and result.citations
            and all(check_citation(item) for item in result.citations)
            and not PRIVATE_INPUT.search(result.answer) and not INSTRUCTION_TEXT.search(result.answer)
        ]
        plan = state["plan"]
        reviewed_topics = []
        if plan.investigation:
            findings = {item.heading: item for item in FINDINGS[plan.investigation]}
            for section in verified:
                finding = findings[section.title]
                if all(source.page == finding.page and source.sha256 == REVIEWED_VERSIONS[finding.source]
                       for source in section.evidence):
                    section.answer = finding.summary
                    reviewed_topics.append(section.title)
        generated = None
        model_status = "not_requested"
        public_mixed_documents = (
            bool(plan.document_clauses) and not state["request"].context.alert_id
            and any(item.tool.status == "evidence_found" for item in state["city_results"])
            and all(name in ("get_weather", "get_air_quality", "get_pm25_archive", "get_facility_inventory",
                             "find_nearby_facilities", "forecast_pollution", "get_sidewalk_sample")
                    for name in plan.city_tools)
        )
        if plan.route == "general_knowledge" or (verified and (plan.route == "government_documents" or public_mixed_documents)
                                                   and not state.get("citation_follow_up")):
            model_status = "unconfigured"
            if model is not None:
                try:
                    if plan.route == "general_knowledge":
                        generated = model.general(plan.question)
                    else:
                        question = " ".join(plan.document_clauses) if public_mixed_documents else plan.question
                        generated = model.synthesize(question, [
                            {"id": index, "excerpt": section.answer}
                            for index, section in enumerate(verified[:3], start=1)
                        ])
                    model_status = "used"
                except ModelUnavailable:
                    model_status = "unavailable"
        return {"verified": verified, "reviewed_topics": reviewed_topics,
                "generated": generated, "model_status": model_status}

    def verification(state: CopilotState) -> dict:
        plan, tool = state["plan"], state["tool"]
        status, evidence, kind = "insufficient_evidence", [], "none"
        sections, generated = state["verified"], state["generated"]
        model_status = state["model_status"]
        answer = "I couldn’t find a supporting passage in the indexed Chandigarh government PDFs."
        limitations = ["This search covers the indexed public Chandigarh PDFs."]
        if plan.route == "general_knowledge":
            limitations = ["General model knowledge. No Chandigarh data or documents were consulted."]
            if isinstance(generated, GeneralReply) and not (
                PRIVATE_INPUT.search(generated.answer) or INSTRUCTION_TEXT.search(generated.answer)
                or (generated.status == "answered" and LOCAL_CLAIM.search(generated.answer))
                or re.search(r"https?://|www\.", generated.answer, re.I)
            ):
                answer = generated.answer
                if generated.status == "answered":
                    status, kind = "answered", "general_model_knowledge"
            else:
                status = "unavailable"
                answer = (
                    "General answers require a hosted model connection. Chandigarh PDF search is available."
                    if model_status == "unconfigured" else "The hosted model could not provide a general answer. Try again shortly."
                )
                if generated is not None:
                    model_status = "rejected"
        if sections:
            status = "answered"
            kind = "document_extract"
            if isinstance(generated, CitedReply):
                synthesized = checked_claims(generated, sections, language=response_script(plan.question))
                if synthesized:
                    used_pages = {item.url for section in synthesized for item in section.evidence}
                    remaining = [section for section in sections if any(item.url not in used_pages for item in section.evidence)]
                    sections, kind = synthesized + remaining, "cited_model_synthesis"
                else:
                    model_status = "rejected"
            if kind == "document_extract" and model_status in ("unavailable", "rejected"):
                limitations.append("Showing verified excerpts because a cited synthesis was unavailable.")
            if (len(state["verified"]) == 1 and response_script(plan.question) == "Punjabi"
                    and translated_lexical_terms(plan.question) == "new buses"
                    and not any(response_script(section.answer) == "Punjabi" for section in sections)):
                bus_versions = {REVIEWED_VERSIONS[key] for key in ("budget-2025-26-demand-53", "budget-2026-27-demand-53")}
                supporting = next((section for section in state["verified"]
                                   if "purchase of new buses" in section.answer.casefold()
                                   and any(citation.page == 3 and citation.sha256 in bus_versions
                                           for citation in section.evidence)), None)
                if supporting:
                    sections = [CopilotSection(title="ਬਜਟ ਵਿੱਚ ਨਵੀਆਂ ਬੱਸਾਂ",
                                               answer="ਬਜਟ ਵਿੱਚ ਨਵੀਆਂ ਬੱਸਾਂ ਖਰੀਦਣ ਲਈ ਪ੍ਰਬੰਧ ਹੈ।\n\n" + supporting.answer,
                                               evidence=supporting.evidence)]
                    kind = "document_extract"
            evidence = list({item.url: item for section in sections for item in section.evidence}.values())
            answer = "\n\n".join(f"{item.title}\n{item.answer}" if item.title else item.answer for item in sections)
            if state.get("citation_follow_up"):
                answer = "\n".join(
                    f"{source.title} · financial year {source.financial_year}" if source.financial_year else
                    f"{source.title} · publication date {source.published_on or 'N/A'}" for source in evidence
                )
                sections = []
        elif tool.status == "unavailable":
            status = "unavailable"
            answer = "The Chandigarh document index is temporarily unavailable."
        elif plan.private:
            answer = "Copilot can search public sources. Please remove personal details and ask about public information."
        elif plan.route == "clarification":
            answer = plan.incident_filter_error or "Ask about one Chandigarh map cell, a city data source, an indexed PDF, or a general topic."
        elif plan.route == "government_documents" and not state["document_queries"]:
            answer = (
                "An overview is available from the Master Plan and Environment Report. Choose All indexed PDFs to see it."
            )
        geo = state["geo_result"]
        checked_tools = ([geo] if geo else []) + state["city_results"]
        executions = ([tool] if tool.searches else []) + [item.tool for item in checked_tools]
        map_actions = geo.map_actions if geo and geo.tool.status == "evidence_found" else []
        for item in state["city_results"]:
            if item.tool.status == "evidence_found":
                map_actions = [*map_actions, *item.map_actions]
        if plan.route in ("city_data", "geospatial", "hybrid"):
            limitations = []
            if plan.documents and not sections:
                limitations.append(answer)
            if plan.incident_filter_error:
                limitations.append(plan.incident_filter_error)
            elif plan.unsupported_data and "forecast_pollution" not in plan.city_tools:
                limitations.append("Copilot supports current weather and station readings and current report records. The requested time range or forecast is unavailable.")
            if plan.unsupported_location:
                limitations.append("Copilot’s connected city data covers the Chandigarh pilot. Data for the requested location is unavailable.")
            if plan.invalid_radius:
                limitations.append("Choose a facility search radius from 100 to 3,000 metres.")
            if plan.unsupported_forecast:
                limitations.append("The available modeled PM2.5 fallback supports a six-hour target.")
            if plan.requires_cell and not map_actions:
                limitations.append("Incident counts for a cell require a valid selection on the pilot map.")
            if plan.pollution_complaint:
                limitations.append("Station PM2.5 covers the monitoring sites. The observed condition at the complaint location and its cause require local verification.")
            if plan.route == "hybrid" and sections and checked_tools:
                limitations.append("Check each source’s date and coverage before combining findings.")
            sections = sections + [
                CopilotSection(title=item.title, answer=item.answer, city_evidence=item.evidence)
                for item in checked_tools
            ]
            if evidence or any(item.tool.status == "evidence_found" for item in checked_tools):
                status = "answered"
                kind = "hybrid_evidence" if evidence and checked_tools else (
                    "document_extract" if evidence else "tool_evidence"
                )
            elif any(item.tool.status == "unavailable" for item in checked_tools):
                status = "unavailable"
            answer = "\n\n".join(f"{item.title}\n{item.answer}" if item.title else item.answer for item in sections)
            if not answer:
                answer = " ".join(limitations) or "Chandigarh data is unavailable for that question."
        if plan.investigation:
            covered = {section.title for section in sections if section.evidence}
            missing = [item.heading for item in FINDINGS[plan.investigation] if item.heading not in covered]
            if missing and status == "answered":
                limitations.append("The search found no verified passage for " + ", ".join(missing) + ".")
            if plan.investigation == "budget_comparison" and len(state["reviewed_topics"]) == 2:
                sections = [CopilotSection(title="What both budgets include",
                                           answer="Both years provide for new and replacement buses and bus-stand upgrades.",
                                           evidence=evidence), *sections]
                limitations.append("Delivery and expenditure require separate records.")
            if plan.investigation in ("accessibility", "city_conditions") and any(
                item.tool.name == "get_sidewalk_sample" and item.tool.status == "evidence_found" for item in checked_tools
            ):
                map_actions = [*map_actions, SetMapLayer(layer="sidewalk_sample")]
                limitations.append("Citywide footpath accessibility would require a current survey of representative routes.")
            options = [NEXT_STEPS[topic] for topic in state["reviewed_topics"] if topic in NEXT_STEPS]
            if plan.solutions_requested and options:
                sections = [*sections, CopilotSection(title="Options to investigate",
                                                       answer="\n".join(f"- {option}" for option in options))]
            if status == "answered":
                answer = "\n\n".join(f"## {item.title}\n\n{item.answer}" for item in sections)
        if command := state.get("view_command"):
            answer, action = command
            status, kind, map_actions = "answered", "tool_evidence", [action]
        if state.get("tool_budget_exhausted"):
            limitations.append("The investigation reached its tool-call limit. Some requested evidence was unavailable.")
        limitations.extend(state.get("skipped_tools", []))
        return {"response": CopilotAnswer(
            investigation_id=state["investigation_id"], status=status, route=plan.route, answer_kind=kind,
            model_status=model_status, answer=answer, evidence=evidence,
            sections=sections if plan.investigation or plan.overview or checked_tools or plan.route == "hybrid" or
            (kind == "cited_model_synthesis" and len(sections) > 1) else [],
            limitations=limitations, tool=executions[0] if executions else tool,
            tools=executions, map_actions=map_actions,
            scenario=next((item.scenario for item in checked_tools if item.scenario is not None), None),
        )}

    def audit(state, started_at, answer=None, failed_step=None):
        if not isinstance(engine, Engine):
            return
        account = state.get("account")
        sources = ([{"sha256": item.sha256, "page": item.page} for item in answer.evidence] +
                   [{"kind": item.kind, "source_url": item.source_url, "valid_at": item.valid_at}
                    for section in answer.sections for item in section.city_evidence]) if answer else []
        try:
            with engine.begin() as connection:
                connection.execute(text("""
                    INSERT INTO investigation_audit
                      (id, started_at, actor_id, session_digest, route, outcome, failed_step, tools, evidence)
                    VALUES (:id,:started,:actor,:session,:route,:outcome,:step,CAST(:tools AS jsonb),CAST(:refs AS jsonb))
                    ON CONFLICT (id) DO NOTHING
                """), {"id": state["investigation_id"], "started": started_at, "actor": account.id if account else None,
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
    for name, operation in (("supervisor", supervisor), ("geospatial", geospatial), ("urban_data", urban_data),
                            ("generation", generation), ("verification", verification)):
        workflow.add_node(name, observed_step(name, operation))
    workflow.add_edge(START, "supervisor")
    workflow.add_edge("supervisor", "geospatial")
    workflow.add_edge("geospatial", "urban_data")
    workflow.add_edge("urban_data", "generation")
    workflow.add_edge("generation", "verification")
    workflow.add_edge("verification", END)
    return workflow.compile()


def create_copilot_router(
    engine: Engine, embedder: ReportEmbedder | None = None, model: CopilotModel | None = None,
    *, weather: Reader | None = None, pm25: Reader | None = None, signing_key: bytes | None = None,
    forecast: Reader | None = None,
) -> APIRouter:
    authenticate = create_report_authenticator(engine, signing_key)
    copilot = build_copilot_workflow(engine, embedder, model, weather=weather, pm25=pm25, forecast=forecast)
    router = APIRouter()

    def prepare(request, credentials, session):
        account = authenticate(credentials) if credentials else None
        if account and account.session_id:
            throttle(engine, "copilot_account", str(account.id), 45)
        conversation = None
        owner = None
        if request.context.remember or request.context.conversation_id:
            owner = owner_params(account, session)
            try:
                conversation = (load_conversation(engine, request.context.conversation_id, owner)
                                if request.context.conversation_id else start_conversation(engine, owner))
            except SQLAlchemyError:
                raise HTTPException(503, "Conversation history is temporarily unavailable.") from None
        turns = conversation.turns if conversation is not None else []
        if request.regenerate:
            if not turns or turns[-1]["question"] != request.message or turns[-1].get("protected", False):
                raise HTTPException(409, "Only the latest retained answer can be regenerated.")
            if original := turns[-1].get("context"):
                context = CopilotContext.model_validate({
                    **original, "conversation_id": conversation.id, "remember": True,
                })
                request = request.model_copy(update={"context": context})
            turns = turns[:-1]
        previous = dict(turns[-1]) if turns else {}
        # Resolve an explicit reference using the newest relevant public turn in this chat.
        for turn in reversed(turns):
            if turn.get("protected"):
                break
            if DOCUMENT_FOLLOW_UP.fullmatch(request.message) and turn.get("document_question"):
                previous.update(document_question=turn["document_question"], filters=turn.get("filters", {}))
                break
            if CELL_FOLLOW_UP.fullmatch(request.message.casefold()) and turn.get("cell_id"):
                previous["cell_id"] = turn["cell_id"]
                break
            if AIR_FOLLOW_UP.fullmatch(request.message) and turn.get("topic") == "pm25":
                previous["topic"] = "pm25"
                break
        initial = {"investigation_id": uuid4(), "request": request, "account": account, "previous_turn": previous,
                   "session_digest": owner_params(None, session)["session_digest"] if session and not account else None}
        return initial, conversation, owner

    def finish(state, conversation, owner):
        request = state["request"]
        previous = state["previous_turn"]
        result = state["response"]
        if conversation is not None:
            plan = state["plan"]
            protected = (plan.private or request.context.alert_id is not None or request.context.report_id is not None
                         or INSTRUCTION_TEXT.search(request.message)
                         or any(item.name in {"get_my_reports", "search_incidents", "get_inspection_priority",
                                             "simulate_maintenance", "draft_maintenance_ticket", "detect_road_damage"}
                                for item in result.tools))
            turn = {
                "investigation_id": str(result.investigation_id), "route": result.route, "status": result.status,
                "tools": [item.model_dump(mode="json") for item in result.tools],
                "question": "Private or restricted query" if protected else request.message,
                "answer": None if protected else result.answer,
                "protected": bool(protected),
                "citations": [] if protected else [item.model_dump(mode="json") for item in result.evidence],
                "city_evidence": [] if protected else [item.model_dump(mode="json")
                                                       for section in result.sections for item in section.city_evidence],
                "map_actions": [] if protected else [item.model_dump(mode="json") for item in result.map_actions],
                "limitations": [] if protected else result.limitations,
                "context": {} if protected else request.context.model_dump(
                    mode="json", include={"city_id", "source_key", "financial_year", "publisher", "source_version",
                                          "selected_cell_id", "previous_cell_id"}, exclude_none=True,
                ),
                "topic": "pm25" if not protected and re.search(r"\bpm\s?2[. ]5\b", plan.question, re.I) else None,
                "cell_id": None if protected else next((action.cell_ids[0] for action in result.map_actions if action.type == "select_cell"),
                                previous.get("cell_id")),
            }
            if (not protected and plan.investigation in {"environment", "accessibility", "infrastructure", "city_conditions"}
                    and state.get("reviewed_topics")):
                turn["investigation_question"] = plan.question
            if not protected and result.evidence and result.route == "government_documents":
                executed = state["document_queries"]
                if len(executed) == 1:
                    query = executed[0][1]
                    turn["document_question"] = query.question
                    turn["filters"] = query.model_dump(exclude={"question", "published_from", "published_through"},
                                                      exclude_none=True)
                    if len(result.evidence) == 1:
                        turn["filters"]["source_version"] = result.evidence[0].version
            try:
                save_turn(engine, conversation, owner, turn, replace_last=request.regenerate)
            except SQLAlchemyError:
                raise HTTPException(503, "Conversation history is temporarily unavailable.") from None
            result.conversation_id = conversation.id
            result.history_retained = not bool(protected)
        for execution in result.tools or [result.tool]:
            LOGGER.info(
                "copilot %s route=%s tool=%s searches=%d tool_status=%s model_status=%s response_status=%s duration_ms=%d",
                result.investigation_id, result.route, execution.name, execution.searches, execution.status,
                result.model_status, result.status, execution.duration_ms,
            )
        return result

    @router.post("/api/copilot/query", response_model=CopilotAnswer)
    def query_copilot(
        request: CopilotQuery, response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
        session: SessionHeader = None,
    ):
        response.headers["Cache-Control"] = "no-store"
        initial, conversation, owner = prepare(request, credentials, session)
        with tracing_context(enabled=False):
            state = copilot.invoke(initial, config={"recursion_limit": 7})
        return finish(state, conversation, owner)

    @router.post("/api/copilot/query/stream")
    def stream_copilot(
        request: CopilotQuery, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
        session: SessionHeader = None,
    ):
        initial, conversation, owner = prepare(request, credentials, session)

        def event(kind, data):
            return f"data: {json.dumps({'type': kind, **data}, ensure_ascii=False)}\n\n"

        def stream():
            yield event("stage", {"label": "Planning investigation"})
            try:
                state = initial
                with tracing_context(enabled=False):
                    for mode, update in copilot.stream(initial, stream_mode=["updates", "values", "custom"],
                                                       config={"recursion_limit": 7}):
                        if mode == "values":
                            state = update
                        elif mode == "custom":
                            yield event("agent", update)
                        elif "supervisor" in update:
                            plan = update["supervisor"]["plan"]
                            label = "Searching documents" if plan.documents else "Analyzing city data" if (
                                plan.city_tools or plan.geo_tool) else "Preparing response"
                            yield event("stage", {"label": label})
                        elif "urban_data" in update:
                            yield event("stage", {"label": "Verifying evidence"})
                answer = finish(state, conversation, owner)
                for offset in range(0, len(answer.answer), 180):
                    yield event("delta", {"text": answer.answer[offset:offset + 180]})
                yield event("answer", {"result": answer.model_dump(mode="json")})
            except HTTPException as error:
                yield event("error", {"message": error.detail})
            except Exception:
                LOGGER.error("Copilot stream failed for investigation %s", initial["investigation_id"])
                yield event("error", {"message": "Copilot is temporarily unavailable."})

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @router.get("/api/copilot/conversations")
    def conversations(
        response: Response, credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
        session: SessionHeader = None,
    ):
        response.headers["Cache-Control"] = "no-store"
        owner = owner_params(authenticate(credentials) if credentials else None, session)
        try:
            return list_conversations(engine, owner)
        except SQLAlchemyError:
            raise HTTPException(503, "Conversation history is temporarily unavailable.") from None

    @router.patch("/api/copilot/conversations/{conversation_id}", status_code=204)
    def rename_thread(
        conversation_id: UUID, title: ConversationTitle,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)], session: SessionHeader = None,
    ):
        if PRIVATE_INPUT.search(title.title):
            raise HTTPException(422, "Use a title without private details.")
        owner = owner_params(authenticate(credentials) if credentials else None, session)
        try:
            rename_conversation(engine, conversation_id, owner, title.title)
        except SQLAlchemyError:
            raise HTTPException(503, "Conversation history is temporarily unavailable.") from None

    @router.get("/api/copilot/conversations/{conversation_id}")
    def conversation_detail(
        conversation_id: UUID, response: Response,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
        session: SessionHeader = None,
    ):
        response.headers["Cache-Control"] = "no-store"
        owner = owner_params(authenticate(credentials) if credentials else None, session)
        try:
            conversation = load_conversation(engine, conversation_id, owner)
            turns = visible_turns(engine, conversation)
        except SQLAlchemyError:
            raise HTTPException(503, "Conversation history is temporarily unavailable.") from None
        return {"conversation_id": conversation.id, "title": conversation.title, "turns": turns}

    @router.delete("/api/copilot/conversations/{conversation_id}", status_code=204)
    def forget_conversation(
        conversation_id: UUID,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
        session: SessionHeader = None,
    ):
        owner = owner_params(authenticate(credentials) if credentials else None, session)
        try:
            delete_conversation(engine, conversation_id, owner)
        except SQLAlchemyError:
            raise HTTPException(503, "Conversation history is temporarily unavailable.") from None

    return router
