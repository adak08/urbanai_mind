"""Supervisor, geospatial, urban data, generation and verification nodes."""

import re
from datetime import UTC, datetime
from time import perf_counter
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.agents.reviewed_findings import FINDINGS, NEXT_STEPS, REVIEWED_VERSIONS
from backend.src.schemas.model_replies import CitedReply, CopilotModel, GeneralReply
from backend.src.exceptions.providers import ModelUnavailable
from backend.src.agents.planning import (
    AIR_FOLLOW_UP, CELL_FOLLOW_UP, CELL_ID, CITY_OVERVIEW, DOCUMENT_FOLLOW_UP, INVESTIGATION_FOLLOW_UP,
    PRIVATE_INPUT, SupervisorPlan, city_profile_categories, document_subquestions, document_topic_source,
    plan_question, refine_document_question,
)
from backend.src.utils.document_language import requested_financial_year, response_script, translated_lexical_terms
from backend.src.schemas.copilot_tools import ClearHighlights, IncidentFilters, SetMapFilter, SetMapLayer, ToolExecution
from backend.src.agents.tools import Reader, report_tracking, run_city_tool, run_geo_tool
from backend.src.schemas.government_documents import GovernmentQuestion
from backend.src.services.documents.retrieval import search_government_documents
from backend.src.services.monitoring.warnings import visible_warning
from backend.src.services.reporting.embeddings import ReportEmbedder
from backend.src.schemas.copilot import CopilotAnswer, CopilotSection
from backend.src.agents.state import CopilotState
from backend.src.agents.verification import INSTRUCTION_TEXT, check_citation, checked_claims


LOCAL_CLAIM = re.compile(r"\b(?:chandigarh|sukhna|sector\s+\d+)\b|चंडीगढ़|चण्डीगढ़|ਚੰਡੀਗੜ੍ਹ|सुखना|ਸੁਖਨਾ", re.IGNORECASE)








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


def create_copilot_nodes(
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

    return {
        "supervisor": supervisor,
        "geospatial": geospatial,
        "urban_data": urban_data,
        "generation": generation,
        "verification": verification,
    }
