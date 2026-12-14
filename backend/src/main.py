import os
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.src.db.engine import create_api_engine
from backend.src.exceptions.handlers import install_exception_handlers
from backend.src.middleware.request_context import request_context
from backend.src.routes.health import create_health_router
from backend.src.integrations.cloudinary import load_cloudinary_photos
from backend.src.config.accounts import environment, validate_configuration
from backend.src.routes.accounts import create_account_router
from backend.src.routes.account_oauth import create_oauth_router
from backend.src.routes.city_profile import create_city_profile_router
from backend.src.config.settings import load_runtime_environment
from backend.src.routes.copilot import create_copilot_router
from backend.src.integrations.gemini import load_copilot_model
from backend.src.routes.current_pm25 import create_current_pm25_router
from backend.src.services.environment.current_pm25 import create_pm25_reader
from backend.src.routes.current_weather import create_current_weather_router
from backend.src.services.environment.current_weather import create_weather_reader
from backend.src.routes.early_warnings import create_early_warnings_router
from backend.src.routes.government_admin import create_government_admin_router
from backend.src.routes.government_documents import create_government_router
from backend.src.routes.grid import create_grid_router
from backend.src.routes.maintenance import create_maintenance_router
from backend.src.routes.pm25_archive import create_pm25_router
from backend.src.services.forecasting.pollution import forecast_pollution
from backend.src.services.authorization.tokens import load_report_jwt_key
from backend.src.services.reporting.embeddings import load_report_embedder
from backend.src.routes.reports import create_reports_router
from backend.src.routes.sidewalk import create_sidewalk_router
from backend.src.routes.weather_archive import create_weather_router


def create_app() -> FastAPI:
    load_runtime_environment()
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before starting the API.")

    validate_configuration()
    production = environment() != "development"
    engine = create_api_engine(database_url)

    @asynccontextmanager
    async def lifespan(_app):
        yield
        engine.dispose()

    app = FastAPI(title="UrbanMind AI", lifespan=lifespan, docs_url=None if production else "/docs",
                  redoc_url=None if production else "/redoc", openapi_url=None if production else "/openapi.json")
    if production:
        logging.getLogger("uvicorn.access").disabled = True
    install_exception_handlers(app)
    app.middleware("http")(request_context)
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

    app.include_router(create_health_router(engine))
    return app
