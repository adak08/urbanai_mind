"""Request orchestration for copilot."""

import json
import re
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import HTTPException, Response, Security
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from langsmith import tracing_context
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from backend.src.services.authentication.sessions import throttle
from backend.src.schemas.model_replies import CopilotModel
from backend.src.repositories.conversations import list_conversations
from backend.src.agents.memory import delete_conversation, load_conversation, rename_conversation
from backend.src.agents.memory import owner_params, save_turn, start_conversation, visible_turns
from backend.src.agents.planning import CELL_FOLLOW_UP, PRIVATE_INPUT
from backend.src.agents.tools import Reader
from backend.src.services.reporting.embeddings import ReportEmbedder
from backend.src.dependencies.authorization import bearer, create_report_authenticator
from backend.src.agents.planning import AIR_FOLLOW_UP, DOCUMENT_FOLLOW_UP
from backend.src.agents.workflow import build_copilot_workflow
from backend.src.schemas.copilot import ConversationTitle, CopilotContext, CopilotQuery
from backend.src.agents.verification import INSTRUCTION_TEXT
from backend.src.agents.telemetry import LOGGER
from backend.src.dependencies.copilot import SessionHeader


def create_copilot_handlers(
    engine: Engine, embedder: ReportEmbedder | None = None, model: CopilotModel | None = None,
    *, weather: Reader | None = None, pm25: Reader | None = None, signing_key: bytes | None = None,
    forecast: Reader | None = None,
) -> dict:
    authenticate = create_report_authenticator(engine, signing_key)
    copilot = build_copilot_workflow(engine, embedder, model, weather=weather, pm25=pm25, forecast=forecast)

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

    return {
        "query_copilot": query_copilot,
        "stream_copilot": stream_copilot,
        "conversations": conversations,
        "rename_thread": rename_thread,
        "conversation_detail": conversation_detail,
        "forget_conversation": forget_conversation,
    }
