"""Bounded, role-aware City Copilot workflow for the Chandigarh pilot."""

from fastapi import APIRouter
from sqlalchemy import Engine
from backend.src.schemas.model_replies import CopilotModel
from backend.src.agents.tools import Reader
from backend.src.services.reporting.embeddings import ReportEmbedder

from backend.src.schemas.copilot import CopilotAnswer

from backend.src.controllers.copilot import create_copilot_handlers


def create_copilot_router(
    engine: Engine, embedder: ReportEmbedder | None = None, model: CopilotModel | None = None,
    *, weather: Reader | None = None, pm25: Reader | None = None, signing_key: bytes | None = None,
    forecast: Reader | None = None,
) -> APIRouter:
    router = APIRouter()
    handlers = create_copilot_handlers(engine, embedder, model, weather=weather, pm25=pm25, signing_key=signing_key, forecast=forecast)
    router.add_api_route("/api/copilot/query", handlers["query_copilot"], methods=["POST"], response_model=CopilotAnswer)
    router.add_api_route("/api/copilot/query/stream", handlers["stream_copilot"], methods=["POST"])
    router.add_api_route("/api/copilot/conversations", handlers["conversations"], methods=["GET"])
    router.add_api_route("/api/copilot/conversations/{conversation_id}", handlers["rename_thread"], methods=["PATCH"], status_code=204)
    router.add_api_route("/api/copilot/conversations/{conversation_id}", handlers["conversation_detail"], methods=["GET"])
    router.add_api_route("/api/copilot/conversations/{conversation_id}", handlers["forget_conversation"], methods=["DELETE"], status_code=204)
    return router
