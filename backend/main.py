import os
import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.cloudinary_photos import load_cloudinary_photos
from backend.account_security import environment, validate_configuration
from backend.accounts import create_account_router
from backend.account_oauth import create_oauth_router
from backend.city_profile import create_city_profile_router
from backend.config import load_runtime_environment
from backend.copilot import create_copilot_router
from backend.copilot_llm import load_copilot_model
from backend.current_pm25 import create_current_pm25_router, create_pm25_reader
from backend.current_weather import create_current_weather_router, create_weather_reader
from backend.early_warnings import create_early_warnings_router
from backend.government_admin import create_government_admin_router
from backend.government_documents import create_government_router
from backend.grid import create_grid_router
from backend.maintenance import create_maintenance_router
from backend.pm25 import create_pm25_router
from backend.pollution_forecast import forecast_pollution
from backend.report_access import load_report_jwt_key
from backend.report_embeddings import load_report_embedder
from backend.reports import create_reports_router
from backend.sidewalk import create_sidewalk_router
from backend.weather import create_weather_router


def create_app() -> FastAPI:
    load_runtime_environment()
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before starting the API.")

    validate_configuration()
    production = environment() != "development"
    engine = create_engine(database_url, pool_size=5, max_overflow=5, pool_timeout=4, pool_pre_ping=True, hide_parameters=True,
                           connect_args={"timeout": 5})
    @asynccontextmanager
    async def lifespan(_app):
        yield
        engine.dispose()

    app = FastAPI(title="UrbanMind AI", lifespan=lifespan, docs_url=None if production else "/docs",
                  redoc_url=None if production else "/redoc", openapi_url=None if production else "/openapi.json")
    logger = logging.getLogger("urbanmind.requests")
    if production:
        logging.getLogger("uvicorn.access").disabled = True

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        if request.url.path.startswith("/api/account"):
            return JSONResponse({"detail": "Check the submitted information."}, status_code=422)
        return await request_validation_exception_handler(request, error)

    @app.exception_handler(SQLAlchemyError)
    async def unavailable(_request, _error):
        return JSONResponse({"detail": "Database temporarily unavailable"}, status_code=503)

    @app.middleware("http")
    async def request_context(request, call_next):
        request_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/account"):
            response.headers["Cache-Control"] = "private, no-store"
        logger.info("request_id=%s method=%s status=%s", request_id, request.method, response.status_code)
        return response
    app.include_router(create_grid_router(engine))
    app.include_router(create_sidewalk_router(engine))
    app.include_router(create_weather_router(engine))
    weather = create_weather_reader()
    pm25_enabled = os.environ.get("ENABLE_LOCAL_PM25_SAMPLE") == "1"
    openaq_key = os.environ.get("OPENAQ_API_KEY", "").strip()
    pm25 = create_pm25_reader(openaq_key) if pm25_enabled else None
    app.include_router(create_current_weather_router(weather))
    embedder = load_report_embedder(os.environ.get("REPORT_EMBEDDING_MODEL_PATH", "").strip())
    app.include_router(create_government_router(engine, embedder))
    signing_key = load_report_jwt_key()
    app.include_router(create_account_router(engine, signing_key))
    app.include_router(create_oauth_router(engine))
    app.include_router(create_city_profile_router(engine, signing_key))
    app.include_router(create_early_warnings_router(engine, signing_key))
    app.include_router(create_maintenance_router(engine, signing_key))
    app.include_router(create_copilot_router(
        engine, embedder, load_copilot_model(), weather=weather, pm25=pm25, signing_key=signing_key,
        forecast=forecast_pollution if pm25_enabled else None,
    ))
    app.include_router(create_government_admin_router(engine, signing_key))
    app.include_router(create_reports_router(
        engine,
        signing_key,
        photo_storage=os.environ.get("REPORT_PHOTO_STORAGE", "postgres").strip(),
        cloudinary_photos=load_cloudinary_photos(),
        report_embedder=embedder,
    ))
    if pm25_enabled:
        app.include_router(create_pm25_router(engine))
        app.include_router(create_current_pm25_router(openaq_key, pm25))
        app.add_api_route("/api/cities/{city_id}/pm25-forecast", forecast_pollution, methods=["GET"])

    @app.get("/health")
    def health() -> dict[str, str]:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

        return {"status": "ok"}

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        try:
            with engine.connect() as connection:
                revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                if revision != "0032":
                    raise HTTPException(503, "Database migration required")
        except SQLAlchemyError:
            raise HTTPException(503, "Database unavailable") from None
        return {"status": "ready"}

    return app
