"""Reports application logic."""

from typing import Literal
from backend.src.dependencies.response import prevent_caching

from fastapi import APIRouter, Depends
from sqlalchemy import Engine
from backend.src.integrations.cloudinary import CloudinaryPhotos
from backend.src.schemas.inspection_priority import InspectionPriority
from backend.src.services.reporting.embeddings import ReportEmbedder

from backend.src.schemas.reports import NearbyReportPage, Report

from backend.src.controllers.reports import create_reports_handlers


def create_reports_router(
    engine: Engine,
    signing_key: bytes | None,
    *,
    photo_storage: Literal["postgres", "cloudinary"] = "postgres",
    cloudinary_photos: CloudinaryPhotos | None = None,
    report_embedder: ReportEmbedder | None = None,
) -> APIRouter:
    router = APIRouter(dependencies=[Depends(prevent_caching)])
    handlers = create_reports_handlers(engine, signing_key, photo_storage=photo_storage, cloudinary_photos=cloudinary_photos, report_embedder=report_embedder)
    router.add_api_route("/api/reports", handlers["submit"], methods=["POST"], response_model=Report, status_code=201, responses={200: {'model': Report}})
    router.add_api_route("/api/reports/with-photo", handlers["submit_with_photo"], methods=["POST"], response_model=Report, status_code=201, responses={200: {'model': Report}})
    router.add_api_route("/api/me/access", handlers["get_access"], methods=["GET"])
    router.add_api_route("/api/me/reports", handlers["list_my_reports"], methods=["GET"], response_model=list[Report])
    router.add_api_route("/api/reports", handlers["list_official_reports"], methods=["GET"], response_model=list[Report])
    router.add_api_route("/api/cities/{city_id}/inspection-priority", handlers["inspection_queue"], methods=["GET"], response_model=list[InspectionPriority])
    router.add_api_route("/api/reports/{report_id}/inspection-review", handlers["inspect_report"], methods=["POST"], status_code=204)
    router.add_api_route("/api/cities/{city_id}/report-cell-counts", handlers["get_report_cell_counts"], methods=["GET"])
    router.add_api_route("/api/reports/{report_id}", handlers["get_report"], methods=["GET"], response_model=Report)
    router.add_api_route("/api/reports/{report_id}/nearby", handlers["get_nearby_reports"], methods=["GET"], response_model=NearbyReportPage)
    router.add_api_route("/api/reports/{report_id}/incident", handlers["decide_incident"], methods=["PATCH"], status_code=204)
    router.add_api_route("/api/reports/{report_id}/photo", handlers["get_photo"], methods=["GET"])
    router.add_api_route("/api/reports/{report_id}/review", handlers["review"], methods=["PATCH"], response_model=Report)
    return router
