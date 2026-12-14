"""Current pm25 application logic."""

from fastapi import APIRouter, Response

from backend.src.services.environment.current_pm25 import create_pm25_reader

def create_current_pm25_router(api_key: str, read=None) -> APIRouter:
    router = APIRouter()
    read = read or create_pm25_reader(api_key)

    @router.get("/api/cities/{city_id}/pm25-current")
    def get_current_pm25(city_id: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return read(city_id)

    return router
