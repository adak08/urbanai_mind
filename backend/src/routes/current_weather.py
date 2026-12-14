"""Current weather application logic."""

from fastapi import APIRouter, Response

from backend.src.services.environment.current_weather import create_weather_reader

def create_current_weather_router(read=None) -> APIRouter:
    router = APIRouter()
    read = read or create_weather_reader()

    @router.get("/api/cities/{city_id}/weather-current")
    def get_current_weather(city_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return read(city_id)

    return router
