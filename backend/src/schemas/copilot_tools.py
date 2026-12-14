"""Copilot tools application logic."""

from typing import Annotated, Literal
from urllib.parse import urlsplit
from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat, StringConstraints, field_validator
from backend.src.schemas.maintenance import ScenarioSummary
from backend.src.schemas.city_ingestion import Category as ProfileCategory

CityTool = Literal["get_weather", "get_air_quality", "get_my_reports", "search_incidents",
                   "get_inspection_priority", "find_nearby_facilities", "forecast_pollution",
                   "simulate_maintenance", "draft_maintenance_ticket", "get_early_warning", "detect_road_damage",
                   "get_project_profile", "get_sidewalk_sample", "get_facility_inventory", "get_pm25_archive",
                   "get_report_tracking", "get_city_profile"]


GeoTool = Literal["get_cell_data", "get_neighbouring_cells"]


ToolName = Literal["search_documents", CityTool, GeoTool]


ToolStatus = Literal["evidence_found", "insufficient_evidence", "unavailable", "not_run", "restricted"]


CellId = Annotated[str, StringConstraints(pattern=r"^8[89][0-9a-f]{13}$")]


Category = Literal["pothole", "damaged_footpath", "missing_curb_ramp", "pedestrian_obstacle",
                   "garbage", "waterlogging", "broken_streetlight", "other"]


FacilityCategory = Literal["hospital", "clinic", "school"]


class ToolExecution(BaseModel):
    name: ToolName = "search_documents"
    status: ToolStatus
    duration_ms: int
    searches: int
    started_at: AwareDatetime | None = None


class ForecastEvidence(BaseModel):
    model: Literal["cams_global"] = "cams_global"
    model_version: str | None = None
    station_id: int | None = None
    model_issue_at: AwareDatetime | None = None
    reference_at: AwareDatetime | None = None
    target_at: AwareDatetime
    concentration_ug_m3: Annotated[FiniteFloat, Field(ge=0)]
    uncertainty: None = None
    unit: Literal["µg/m³"]


class CityEvidence(BaseModel):
    source: str
    source_url: str
    kind: Literal["estimated", "measured", "reported", "reviewed", "geospatial", "predicted", "simulated", "reference"]
    scope: str
    freshness: Literal["current", "recent", "stale", "snapshot", "unavailable"]
    valid_at: AwareDatetime | None = None
    retrieved_at: AwareDatetime | None = None
    forecast: ForecastEvidence | None = None

    @field_validator("source_url")
    @classmethod
    def safe_source_url(cls, value: str) -> str:
        if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
            raise ValueError("Invalid source URL")
        if value.startswith("/") and not value.startswith("//"):
            return value
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None:
            raise ValueError("Invalid source URL")
        return value


class IncidentFilters(BaseModel, extra="forbid"):
    min_priority: Annotated[float, Field(ge=0, le=100)] | None = None
    radius_m: Annotated[int, Field(ge=100, le=3000)] | None = None
    submitted_from: AwareDatetime | None = None
    submitted_before: AwareDatetime | None = None
    review: Literal["verified", "unverified", "needs_information", "rejected"] = "verified"
    maintenance: Literal["unresolved", "closed"] | None = None


class CellMapAction(BaseModel):
    type: Literal["select_cell", "highlight_features", "fit_bounds"]
    resolution: Literal[8, 9]
    cell_ids: Annotated[list[CellId], Field(min_length=1, max_length=7)]


class ClearHighlights(BaseModel):
    type: Literal["clear_highlights"] = "clear_highlights"


class SetMapLayer(BaseModel):
    type: Literal["set_layer"] = "set_layer"
    layer: Literal["pilot_grid", "sidewalk_sample", "critical_facilities", "station_observations", "pm25_forecast"]


class SetMapFilter(BaseModel):
    type: Literal["set_filter"] = "set_filter"
    filter: Literal["all", "partial", "full"]


class SetProfileLayer(BaseModel):
    type: Literal["set_profile_layer"] = "set_profile_layer"
    category: ProfileCategory


MapAction = Annotated[CellMapAction | ClearHighlights | SetMapLayer | SetMapFilter | SetProfileLayer, Field(discriminator="type")]


class ToolResult(BaseModel):
    tool: ToolExecution
    title: str
    answer: str
    evidence: list[CityEvidence] = Field(default_factory=list)
    map_actions: list[MapAction] = Field(default_factory=list)
    scenario: ScenarioSummary | None = None
