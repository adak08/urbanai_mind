"""Check real government evidence against direct search and one bounded Copilot investigation."""

import json
import os
from time import perf_counter
from statistics import median
from uuid import uuid4

from langsmith import tracing_context
from sqlalchemy import create_engine, text

from backend.src.schemas.copilot import CopilotQuery
from backend.src.agents.workflow import build_copilot_workflow
from backend.src.utils.document_language import response_script
from backend.src.schemas.government_documents import GovernmentQuestion
from backend.src.services.documents.retrieval import search_government_documents
from backend.src.services.reporting.embeddings import load_report_embedder


CASES = (
    ("What area does the Chandigarh Master Plan cover?", (("Master Plan Area", 1),)),
    ("What area does the Chandigarh Master Plan cover and what does the budget say about new buses?",
     (("Master Plan Area", 1), ("Demand No. 53", 3))),
    ("What is the budget figure for an offshore wind farm in Chandigarh?", ()),
)

INVESTIGATIONS = (
    ("What is UrbanMind AI?", {"get_project_profile"}, {"UrbanMind AI"}, (), "Chandigarh pilot"),
    ("What are the environmental problems and possible solutions in Chandigarh?",
     {"search_documents", "get_air_quality", "get_weather", "get_pm25_archive"},
     {"Air pollution", "Water quality", "Stormwater", "Latest readings in the loaded archive", "Options to investigate"},
     (29, 39, 28), "Sukhna and Attawa"),
    ("Investigate Chandigarh footpath accessibility", {"search_documents", "get_sidewalk_sample"},
     {"Historical footpath evidence", "Street design context"}, (13,), "historical labels"),
    ("What are the infrastructure priorities in Chandigarh?", {"search_documents", "get_facility_inventory"},
     {"Road and transport", "Urban works", "Mapped public facilities"}, (3, 4), "stormwater drainage"),
    ("Compare the 2025–26 and 2026–27 budgets for transport", {"search_documents"},
     {"What both budgets include"}, (3, 3), "Both years provide"),
    ("Investigate Chandigarh's environmental issues, footpath accessibility and infrastructure priorities. Suggest solutions.",
     {"search_documents", "get_air_quality", "get_weather", "get_pm25_archive", "get_sidewalk_sample", "get_facility_inventory"},
     {"Water quality", "Historical footpath evidence", "Urban works", "Options to investigate"}, (29, 39, 28, 13, 3),
     "historical labels"),
    ("ਬਜਟ ਵਿੱਚ ਨਵੀਆਂ ਬੱਸਾਂ ਬਾਰੇ ਕੀ ਹੈ?", {"search_documents"}, set(), (3,), "buses"),
)


def hits(citations, expected):
    if not expected:
        return not citations
    return all(any(label in item.title and item.page == page for item in citations) for label, page in expected)


def main():
    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"timeout": 3})
    embedder = load_report_embedder(os.getenv("REPORT_EMBEDDING_MODEL_PATH", ""))
    workflow = build_copilot_workflow(engine, embedder)
    failures = 0
    timings, retries, failed_tools = [], [], []
    direct_scores, agent_scores, direct_timings = [], [], []
    citations = set()

    def investigate(question, previous=None):
        started = perf_counter()
        state = workflow.invoke({"investigation_id": uuid4(), "request": CopilotQuery(message=question),
                                 "account": None, "previous_turn": previous or {}}, config={"recursion_limit": 7})
        timings.append(1000 * (perf_counter() - started))
        retries.append(state["retry_count"])
        failed_tools.extend(item.name for item in state["response"].tools if item.status == "unavailable")
        answer = state["response"]
        citations.update((item.sha256, item.url.rsplit("#page=", 1)[0], item.page) for item in answer.evidence)
        return answer

    try:
        with tracing_context(enabled=False):
            for question, expected in CASES:
                started = perf_counter()
                direct = search_government_documents(engine, GovernmentQuestion(question=question), embedder)
                direct_ms = round((perf_counter() - started) * 1000, 1)
                started = perf_counter()
                agent = investigate(question)
                agent_ms = round((perf_counter() - started) * 1000, 1)
                direct_timings.append(direct_ms)
                direct_scores.append(hits(direct.citations, expected))
                agent_scores.append(hits(agent.evidence, expected) and (bool(expected) or agent.status == "insufficient_evidence"))
                failures += not agent_scores[-1]
                print(json.dumps({
                    "question": question, "direct_met_check": hits(direct.citations, expected),
                    "copilot_met_check": hits(agent.evidence, expected), "direct_ms": direct_ms,
                    "copilot_ms": agent_ms, "copilot_searches": agent.tool.searches,
                    "copilot_pages": [citation.url for citation in agent.evidence],
                }))
            for question, tools, headings, pages, detail in INVESTIGATIONS:
                agent = investigate(question)
                passed = (
                    agent.status == "answered" and {item.name for item in agent.tools} == tools
                    and headings <= {item.title for item in agent.sections}
                    and tuple(item.page for item in agent.evidence) == pages and detail.casefold() in agent.answer.casefold()
                )
                if response_script(question) == "Punjabi":
                    passed = passed and response_script(agent.answer) == "Punjabi"
                if "get_sidewalk_sample" in tools:
                    passed = passed and any(item.type == "set_layer" and item.layer == "sidewalk_sample"
                                            for item in agent.map_actions)
                failures += not passed
                print(json.dumps({"question": question, "passed": passed, "route": agent.route,
                                  "pages": [item.page for item in agent.evidence]}))
            previous = {"investigation_question": "what are the environmental problems in chandigarh?"}
            follow_up = investigate("What can we do?", previous)
            followed = follow_up.status == "answered" and "Options to investigate" in follow_up.answer
            failures += not followed
            print(json.dumps({"case": "investigation follow-up", "passed": followed}))
            with engine.connect() as connection:
                indexed_citations = set(connection.execute(text("""
                    SELECT DISTINCT d.sha256,d.source_url,p.page_number
                    FROM government_documents d JOIN government_passages p ON p.document_id=d.id
                    WHERE d.jurisdiction='IN-CH'
                """)).all())
                stations = connection.execute(text("""
                    SELECT s.location_id, s.sensor_id, count(DISTINCT r.observed_at) AS n
                    FROM pm25_samples s JOIN pm25_readings r ON r.sample_sha256=s.sha256 WHERE s.city_id='IN-CH'
                    GROUP BY s.location_id,s.sensor_id
                """)).all()
            answer = investigate("Summarize historical PM2.5 readings in Chandigarh")
            passed = bool(stations) and all(f"{row.n:,} distinct observations" in answer.answer for row in stations)
            failures += not passed
            print(json.dumps({"case": "Station history counts checked against SQL", "passed": passed}))
            missing_citations = citations - indexed_citations
            failures += len(missing_citations)
            print(json.dumps({"matched_cases": len(direct_scores), "direct_correct": sum(direct_scores),
                              "agent_correct": sum(agent_scores), "direct_median_ms": round(median(direct_timings), 1),
                              "verified_citations": len(citations) - len(missing_citations),
                              "citations_checked": len(citations)}))
            print(json.dumps({"cases": len(timings), "passed": len(timings)-failures, "median_ms": round(median(timings), 1),
                              "retrieval_retries": sum(retries), "unavailable_tools": failed_tools,
                              "hosted_model_calls": 0}))
    finally:
        engine.dispose()
    if failures:
        raise SystemExit(f"{failures} Copilot check(s) failed")


if __name__ == "__main__":
    main()
