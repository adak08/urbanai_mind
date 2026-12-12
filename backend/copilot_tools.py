"""Typed, read-only evidence for the Chandigarh Copilot."""

from datetime import UTC, datetime, timedelta
from math import isfinite
from time import perf_counter
from typing import Annotated, Callable, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat, StringConstraints, field_validator, validate_call
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.inspection_priority import PRIORITY_SCORES
from backend.early_warnings import visible_warning
from backend.maintenance import ScenarioInput, ScenarioSummary, build_draft, save_scenario
from backend.openaq import PM25_UNIT
from backend.report_access import ReportAccount
from backend.city_ingestion import CATEGORIES, Category as ProfileCategory
from backend.city_profile import cell_profile, profile_records, profile_sources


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
Reader = Callable[[str], dict]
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


CELLS = text("""
    SELECT cell.h3_id, cell.resolution, cell.is_partial,
           boundary.provenance->>'snapshot_retrieved_date' AS snapshot_date,
           round((ST_Area(cell.geom::geography) / 1000000)::numeric, 3) AS area_km2
    FROM geo_cells AS anchor
    JOIN geo_cells AS cell ON cell.city_id = anchor.city_id AND cell.resolution = anchor.resolution
        AND (cell.h3_id = anchor.h3_id OR (:neighbours AND ST_DWithin(cell.full_geom, anchor.full_geom, 1e-9)))
    JOIN geo_boundaries AS boundary ON boundary.city_id = cell.city_id
    WHERE anchor.city_id = :city_id AND anchor.h3_id = :cell_id
    ORDER BY cell.h3_id
    LIMIT 7
""")
OWN_REPORTS = text("""
    SELECT id, category, verification_status, submitted_at
    FROM citizen_reports WHERE city_id = :city_id AND user_id = :account_id
    ORDER BY submitted_at DESC, id DESC LIMIT 5
""")
INCIDENT_CONDITIONS = """
WHERE report.city_id = :city_id AND report.status = 'submitted' AND report.verification_status = :review
            AND (CAST(:category AS text) IS NULL OR report.category = :category)
            AND (CAST(:submitted_from AS timestamptz) IS NULL OR report.submitted_at >= :submitted_from)
            AND (CAST(:submitted_before AS timestamptz) IS NULL OR report.submitted_at < :submitted_before)
            AND (CAST(:maintenance AS text) IS NULL OR
                 (:maintenance = 'unresolved' AND COALESCE(task.status, 'reopened') <> 'closed') OR
                 (:maintenance = 'closed' AND task.status = 'closed'))
"""

# Score canonical groups before restricting submissions by geography or time.
SCORED_REPORTS = f"""
    WITH priorities AS ({PRIORITY_SCORES}), matches AS (
        SELECT report.id, report.h3_id, report.geom, report.submitted_at,
               COALESCE(report.incident_id, report.id) AS group_id,
               priority.score, priority.category AS ranked_category, priority.severity,
               priority.unresolved_days, priority.facility_status, priority.facility_distance_m,
               priority.severity_points, priority.facility_points, priority.duration_points, priority.reviewed_at
        FROM citizen_reports report
        LEFT JOIN maintenance_tasks task ON task.incident_id=report.incident_id
        LEFT JOIN priorities priority ON COALESCE(priority.incident_id,priority.report_id)=COALESCE(report.incident_id,report.id)
        {INCIDENT_CONDITIONS}
          AND (CAST(:min_priority AS float8) IS NULL OR priority.score >= :min_priority)
    )
"""
INCIDENT_SCOPES = """
    , scopes AS (
        SELECT cell_id, position FROM unnest(CAST(:cell_ids AS text[])) WITH ORDINALITY AS lookup(cell_id, position)
    ), scoped AS (
        SELECT scope.cell_id, scope.position, m.*
        FROM scopes scope LEFT JOIN geo_cells cell ON cell.city_id=:city_id AND cell.h3_id=scope.cell_id
        LEFT JOIN matches m ON scope.cell_id IS NULL OR CASE WHEN CAST(:radius_m AS integer) IS NULL
            THEN ST_Covers(cell.geom,m.geom)
            ELSE ST_DWithin(ST_PointOnSurface(cell.geom)::geography,m.geom::geography,:radius_m) END
    )
"""
INCIDENT_COUNTS = text(SCORED_REPORTS + INCIDENT_SCOPES + """
    SELECT cell_id,count(id) AS reports,count(DISTINCT group_id) AS groups,
           max(submitted_at) AS latest_submission, max(score) AS peak_priority
    FROM scoped GROUP BY position,cell_id ORDER BY position
""")
FILTERED_PRIORITY = text(SCORED_REPORTS + INCIDENT_SCOPES + """
    SELECT DISTINCT group_id, ranked_category AS category, score, severity, unresolved_days, facility_status,
           facility_distance_m, severity_points, facility_points, duration_points, reviewed_at
    FROM scoped WHERE ranked_category IS NOT NULL
    ORDER BY score DESC NULLS LAST, unresolved_days DESC, group_id LIMIT 5
""")
HOTSPOT_COUNTS = text(SCORED_REPORTS + """
    SELECT cell.h3_id AS cell_id, count(*) AS reports,count(DISTINCT m.group_id) AS groups,
           max(m.submitted_at) AS latest_submission,max(m.score) AS peak_priority
    FROM matches m JOIN geo_cells cell ON cell.city_id=:city_id AND cell.h3_id=m.h3_id AND cell.resolution=9
    GROUP BY cell.h3_id ORDER BY groups DESC, reports DESC, cell.h3_id LIMIT 5
""")

NEARBY_FACILITIES = text("""
    WITH site AS (
        SELECT ST_PointOnSurface(geom)::geography AS point FROM geo_cells
        WHERE city_id = :city_id AND h3_id = :cell_id
    ), snapshot AS (
        SELECT sha256, source_at, retrieved_at, source_url FROM facility_snapshots
        WHERE city_id = :city_id ORDER BY source_at DESC, retrieved_at DESC, sha256 LIMIT 1
    )
    SELECT snapshot.source_at, snapshot.retrieved_at, snapshot.source_url, nearby.*
    FROM site CROSS JOIN snapshot
    LEFT JOIN LATERAL (
        SELECT feature.osm_type, feature.osm_id, feature.category, feature.name,
               ST_Distance(feature.point, site.point) AS distance_m
        FROM critical_facilities AS feature
        WHERE feature.snapshot_sha256 = snapshot.sha256
            AND (CAST(:facility_category AS text) IS NULL OR feature.category = :facility_category)
            AND ST_DWithin(feature.point, site.point, :radius_m)
        ORDER BY distance_m, feature.osm_type, feature.osm_id LIMIT 10
    ) AS nearby ON true
""")
SIDEWALK_LABELS = text("""
    WITH snapshot AS (
        SELECT sha256, retrieved_at FROM sidewalk_samples WHERE city_id = :city_id
        ORDER BY retrieved_at DESC, sha256 DESC LIMIT 1
    )
    SELECT snapshot.retrieved_at, count(labels.label_id) AS total,
           count(*) FILTER (WHERE labels.label_type = 'CurbRamp') AS curb_ramps,
           count(*) FILTER (WHERE labels.label_type = 'NoCurbRamp') AS missing_ramps,
           count(*) FILTER (WHERE labels.label_type = 'SurfaceProblem') AS surface_problems,
           count(*) FILTER (WHERE labels.label_type = 'Obstacle') AS obstacles,
           count(*) FILTER (WHERE labels.label_type = 'NoSidewalk') AS missing_footpaths,
           min(labels.image_capture_month) AS first_imagery, max(labels.image_capture_month) AS last_imagery
    FROM snapshot LEFT JOIN sidewalk_labels AS labels ON labels.sample_sha256 = snapshot.sha256
        AND (CAST(:cell_id AS text) IS NULL OR EXISTS (
            SELECT 1 FROM geo_cells AS cell WHERE cell.city_id = :city_id AND cell.h3_id = :cell_id
                 AND ST_Covers(cell.geom, labels.geom)
        ))
    GROUP BY snapshot.retrieved_at
""")
FACILITY_INVENTORY = text("""
    WITH snapshot AS (
        SELECT sha256, source_at, retrieved_at FROM facility_snapshots WHERE city_id = :city_id
        ORDER BY source_at DESC, retrieved_at DESC, sha256 LIMIT 1
    )
    SELECT source_at, retrieved_at, category, count(*) AS total
    FROM snapshot JOIN critical_facilities ON snapshot.sha256 = critical_facilities.snapshot_sha256
    GROUP BY source_at, retrieved_at, category ORDER BY category
""")
PM25_ARCHIVE = text("""
    WITH readings AS (
        SELECT DISTINCT ON (s.location_id,s.sensor_id,r.observed_at)
            s.location_id,s.sensor_id,s.station_name,s.archive_url,s.retrieved_at,r.observed_at,r.concentration_ug_m3
        FROM pm25_samples s JOIN pm25_readings r ON r.sample_sha256=s.sha256 WHERE s.city_id=:city_id
        ORDER BY s.location_id,s.sensor_id,r.observed_at,s.retrieved_at DESC,s.sha256
    )
    SELECT DISTINCT ON (location_id,sensor_id) *,
           min(observed_at) OVER station AS first_at, count(*) OVER station AS readings
    FROM readings WINDOW station AS (PARTITION BY location_id,sensor_id)
    ORDER BY location_id,sensor_id,observed_at DESC
""")


def project_profile() -> list[tuple[str, str, str]]:
    return [
        ("Government documents", "/government", "Search indexed Chandigarh PDFs with citations and publication context."),
        ("Chandigarh pilot map", "/#map-title", "Inspect the 2D H3 map, nearby OpenStreetMap facilities, and a historical Project Sidewalk sample."),
        ("Air and weather", "/", "See OpenAQ station PM2.5, Open-Meteo weather estimates, and the coarse CAMS forecast."),
        ("Citizen reports", "/reports", "Manage your own reports. Authorized officials can review reports and investigate incidents."),
        ("Early warnings", "/early-warnings", "Review evidence-backed anomaly alerts. Reporting alerts require official access."),
        ("Official maintenance", "/reports/official/maintenance", "Authorized officials can simulate repairs, draft internal work, or update human-reviewed tasks."),
    ]


def nearby_facilities(engine: Engine, city_id: str, cell_id: CellId | None,
                      category: FacilityCategory | None, radius_m: int):
    if cell_id is None:
        return "insufficient_evidence", "Choose an H3 cell before searching for nearby facilities.", []
    rows = read_rows(engine, NEARBY_FACILITIES, city_id=city_id, cell_id=cell_id,
                     facility_category=category, radius_m=radius_m)
    if not rows:
        return "insufficient_evidence", "The pilot cell or a reviewed facility snapshot is unavailable.", []
    source = rows[0]
    evidence = CityEvidence(
        source="© OpenStreetMap contributors · ODbL", source_url=source.source_url, kind="geospatial",
        scope=f"Mapped pilot facilities within {radius_m} m of a point in H3 cell {cell_id} · coverage may be incomplete",
        freshness="snapshot", valid_at=source.source_at, retrieved_at=source.retrieved_at,
    )
    entries = [
        f"{row.name or 'Unnamed ' + row.category} · {row.category} · {row.distance_m:.0f} m · OSM {row.osm_type} {row.osm_id}"
        for row in rows if row.osm_id
    ]
    references = [
        CityEvidence(source=row.name or f"OpenStreetMap {row.category}",
                     source_url=f"https://www.openstreetmap.org/{row.osm_type}/{row.osm_id}",
                     kind="geospatial", scope=f"{row.category} · {row.distance_m:.0f} m from the representative cell point",
                     freshness="snapshot", valid_at=source.source_at, retrieved_at=source.retrieved_at)
        for row in rows if row.osm_id
    ]
    return ("evidence_found", "\n".join(entries) or "The current inventory contains no matching mapped facilities in this radius.",
            [evidence, *references])


def read_rows(engine: Engine, statement, **params):
    with engine.connect() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
        return connection.execute(statement, params).mappings().all()


def city_weather(read: Reader | None, city_id: str):
    if read is None:
        return None
    data = read(city_id)
    labels = {"temperature_2m": "Temperature", "relative_humidity_2m": "Humidity",
              "precipitation": "Precipitation", "wind_speed_10m": "Wind speed"}
    values = [f"{label}: {data['values'][key]:g} {data['units'][key]}" if data["values"][key] is not None
              else f"{label}: N/A" for key, label in labels.items()]
    source = CityEvidence(
        source=data["source"], source_url=data["source_url"], kind="estimated",
        scope="Chandigarh reference point", freshness=data["status"],
        valid_at=data["valid_at"], retrieved_at=data["retrieved_at"],
    )
    return f"{data['status'].capitalize()} weather model estimate. " + "; ".join(values) + ".", [source]


def city_air_quality(read: Reader | None, city_id: str):
    if read is None:
        return None
    data = read(city_id)
    if data["unit"] != PM25_UNIT:
        raise ValueError("Unexpected station concentration unit")
    rows, evidence = [], []
    for station in data["stations"]:
        value, freshness = station["concentration_ug_m3"], station["status"]
        observed, retrieved = station["valid_at"], station["retrieved_at"]
        if value is not None and (
            not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) or value < 0
            or not isinstance(observed, datetime) or observed.utcoffset() is None
            or not isinstance(retrieved, datetime) or retrieved.utcoffset() is None or observed > retrieved
        ):
            freshness, value, observed, retrieved = "unavailable", None, None, None
        reading = "N/A" if value is None else f"{value:g} {data['unit']}"
        period = station.get("averaging_period_minutes")
        interval = f" Averaging period: {period} min." if type(period) is int and 1 <= period <= 1440 else ""
        rows.append(f"{station['name']}: {reading} ({freshness}).{interval}")
        evidence.append(CityEvidence(
            source=data["source"], source_url=station["source_url"], kind="measured",
            scope=f"{station['name']} station · sensor {station['sensor_id']}", freshness=freshness,
            valid_at=observed, retrieved_at=retrieved,
        ))
    return "\n".join(rows + ["Station PM2.5 readings only. Overall AQI is unavailable."]), evidence


@validate_call(config={"arbitrary_types_allowed": True})
def run_city_tool(
    name: CityTool, engine: Engine | None, city_id: Literal["IN-CH"], account: ReportAccount | None,
    weather: Reader | None, pm25: Reader | None, category: Category | None, cell_id: CellId | None,
    neighbouring_cells: Annotated[list[CellId], Field(max_length=6)],
    facility_category: FacilityCategory | None = None, facility_radius_m: Annotated[int, Field(ge=100, le=3000)] = 500,
    forecast: Reader | None = None,
    scenario_count: Annotated[int, Field(ge=1, le=25)] | None = None, incident_id: UUID | None = None, alert_id: UUID | None = None,
    incident_filters: IncidentFilters | None = None, rank_cells: bool = False,
    profile_categories: Annotated[tuple[ProfileCategory, ...], Field(max_length=6)] = (),
) -> ToolResult:
    started = perf_counter()
    title = {
        "get_weather": "Chandigarh weather", "get_air_quality": "Chandigarh station PM2.5",
        "get_my_reports": "Your reports", "search_incidents": "Incident counts",
        "get_inspection_priority": "Inspection priority",
        "find_nearby_facilities": "Nearby mapped facilities",
        "forecast_pollution": "Six-hour PM2.5 model forecast",
        "simulate_maintenance": "Hypothetical maintenance scenario",
        "draft_maintenance_ticket": "Internal maintenance draft",
        "get_early_warning": "Early warning evidence",
        "detect_road_damage": "Infrastructure image assessment",
        "get_project_profile": "UrbanMind AI",
        "get_city_profile": "Chandigarh city profile",
        "get_sidewalk_sample": "Historical footpath evidence",
        "get_facility_inventory": "Mapped public facilities",
        "get_pm25_archive": "Latest readings in the loaded archive",
    }[name]
    sources = []
    actions = []
    scenario = None
    status = "evidence_found"
    required_role = {
        "get_my_reports": "citizen", "search_incidents": "official", "get_inspection_priority": "official",
        "simulate_maintenance": "official", "draft_maintenance_ticket": "official",
        "detect_road_damage": "official",
    }.get(name)
    try:
        if required_role and (not account or account.role != required_role):
            status, answer = "restricted", f"Sign in with authorized {required_role} reporting access to see this information."
        elif name in ("get_weather", "get_air_quality"):
            result = city_weather(weather, city_id) if name == "get_weather" else city_air_quality(pm25, city_id)
            if result is None:
                status, answer = "insufficient_evidence", "This data source is unavailable in this environment."
            else:
                answer, sources = result
                if all(source.freshness == "unavailable" for source in sources):
                    status = "insufficient_evidence"
        elif name == "find_nearby_facilities":
            status, answer, sources = nearby_facilities(engine, city_id, cell_id, facility_category, facility_radius_m)
        elif name == "get_city_profile":
            if engine is None:
                return tool_result(name, started, title, "City profile is unavailable.", "insufficient_evidence")
            requested = profile_categories or CATEGORIES
            with engine.begin() as connection:
                connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                if cell_id:
                    try:
                        scoped = {item["category"]: item for item in cell_profile(connection, cell_id)["categories"]}
                    except LookupError:
                        return tool_result(name, started, title, "This cell is outside the loaded Chandigarh grid.", "insufficient_evidence")
                    selected = [source for category in requested for source in scoped[category]["sources"]]
                else:
                    selected = [source for source in profile_sources(connection)["sources"] if source["category"] in requested]
                rows = [row for category in profile_categories for row in profile_records(
                    connection, category, cell_id, limit=8 if len(profile_categories) == 1 else 3,
                )]
            lines = []
            for category in requested:
                label = category.replace("_", " ").capitalize()
                category_sources = [source for source in selected if source["category"] == category]
                if not category_sources:
                    lines.append(f"- {label}: N/A. No reviewed source is available.")
                for source in category_sources:
                    coverage = f"{source['records']} reviewed records citywide"
                    if cell_id:
                        coverage = (f"{source['matching_records']} mapped records intersect H3 {cell_id}"
                                    if source["spatial_records"] else "citywide only, H3 value N/A")
                    lines.append(f"- {source['title']}: {coverage} ({source['freshness']}). {source['coverage']}")
            if not selected or (cell_id and not any(source["matching_records"] for source in selected)):
                status = "insufficient_evidence"
            if len(profile_categories) == 1 and any(row["geometry"] for row in rows):
                actions = [SetProfileLayer(category=profile_categories[0])]
            for row in rows:
                if row["metric"]:
                    value = f"{row['value']} {row['unit']}" if row["value"] is not None else "N/A"
                    details = ", ".join(str(item) for item in (row["status"], row["observed_on"], row["locator"]) if item)
                    lines.append(f"- {row['label']}: {row['metric']} {value}" + (f" ({details})." if details else "."))
                elif cell_id:
                    lines.append(f"- {row['label']} ({row['status']}, {row['locator']}).")
            answer = "\n".join(lines)
            sources = [CityEvidence(source=s["publisher"], source_url=s["source_url"], scope=s["coverage"],
                                    kind="geospatial" if s["category"] in {"roads", "footpaths", "drainage"} else "reference",
                                    freshness="stale" if s["freshness"] == "stale" else "snapshot", retrieved_at=s["retrieved_at"])
                       for s in selected]
        elif name == "get_project_profile":
            profile = project_profile()
            answer = ("UrbanMind AI is a Chandigarh pilot for exploring city evidence and planning inspections.\n\n" +
                      "\n".join(f"- **{label}** — {description}" for label, _, description in profile) +
                      "\n\nStation readings cover individual monitoring sites. The boundary and facility inventory are approximate. "
                      "The footpath sample is historical, the custom pollution and road-damage models are unavailable, "
                      "and approved maintenance tasks stay within this application.")
            sources = [CityEvidence(source="UrbanMind AI", source_url=url, kind="reference",
                                    scope=label, freshness="snapshot") for label, url, _ in profile]
        elif name == "get_sidewalk_sample":
            if cell_id and not read_rows(engine, CELLS, city_id=city_id, cell_id=cell_id, neighbours=False):
                return tool_result(name, started, title, "That cell is outside the loaded Chandigarh pilot grid.", "insufficient_evidence")
            rows = read_rows(engine, SIDEWALK_LABELS, city_id=city_id, cell_id=cell_id)
            if not rows or not rows[0].total:
                status, answer = "insufficient_evidence", (
                    "The loaded historical sample has no labels in this cell." if rows else "Historical sidewalk data is unavailable."
                )
            else:
                row = rows[0]
                scope = f"H3 {cell_id}" if cell_id else "Project Sidewalk Region 18 sample"
                answer = (f"**{row.total} historical labels** in {scope}. The sample includes {row.curb_ramps} curb ramps, "
                          f"{row.missing_ramps} missing curb ramps, {row.surface_problems} surface-problem labels, "
                          f"{row.obstacles} obstacles and {row.missing_footpaths} missing-footpath labels. "
                          f"Imagery months in the sample range from {row.first_imagery or 'N/A'} to {row.last_imagery or 'N/A'}. "
                          "These crowd labels do not establish current conditions or represent all Chandigarh footpaths.")
                sources = [CityEvidence(
                    source="Project Sidewalk Chandigarh", source_url="https://sidewalk-chandigarh.cs.washington.edu/",
                    kind="reported", scope=scope, freshness="snapshot", retrieved_at=row.retrieved_at,
                )]
        elif name == "get_facility_inventory":
            rows = read_rows(engine, FACILITY_INVENTORY, city_id=city_id)
            if not rows:
                status, answer = "insufficient_evidence", "The Chandigarh facility snapshot is unavailable."
            else:
                answer = (", ".join(f"{row.total} {row.category} features" for row in rows) +
                          ". The snapshot counts mapped objects within the pilot boundary. Site duplication and incomplete coverage are possible.")
                sources = [CityEvidence(
                    source="© OpenStreetMap contributors", source_url="https://www.openstreetmap.org/copyright",
                    kind="geospatial", scope="Facility inventory inside the approximate pilot boundary", freshness="snapshot",
                    valid_at=rows[0].source_at, retrieved_at=rows[0].retrieved_at,
                )]
        elif name == "get_pm25_archive":
            rows = read_rows(engine, PM25_ARCHIVE, city_id=city_id)
            if not rows:
                status, answer = "insufficient_evidence", "The station archive is unavailable."
            else:
                entries = [f"- {row.station_name}: {row.concentration_ug_m3:g} {PM25_UNIT} at "
                           f"{row.observed_at.isoformat()}. Archive coverage: {row.readings:,} distinct observations "
                           f"since {row.first_at.date().isoformat()}." for row in rows]
                answer = "\n".join(entries) + "\n\nArchived station observations have gaps and can lag current conditions."
                sources = [CityEvidence(source="CPCC / CPCB, via the OpenAQ archive", source_url=row.archive_url,
                                        kind="measured", scope=row.station_name, freshness="snapshot",
                                        valid_at=row.observed_at, retrieved_at=row.retrieved_at) for row in rows]
        elif name == "detect_road_damage":
            status, answer = "insufficient_evidence", "No road-damage detector has passed validation. Use manual official review."
        elif name == "forecast_pollution":
            if forecast is None:
                status, answer = "insufficient_evidence", "PM2.5 forecast data is unavailable in this environment."
            else:
                result = forecast(city_id)
                prediction = ForecastEvidence.model_validate(result)
                if prediction.target_at <= result["retrieved_at"]:
                    return tool_result(name, started, title, "The forecast target has already passed.", "insufficient_evidence")
                answer = (f"CAMS Global predicts {prediction.concentration_ug_m3:g} {prediction.unit} at "
                          f"{prediction.target_at.isoformat()} for the coarse model grid covering the Chandigarh reference point. "
                          "Provider model issue time and uncertainty are unavailable.")
                sources = [CityEvidence(source=result["source"], source_url=result["source_url"], kind="predicted",
                                        scope="Chandigarh reference point · coarse model grid", freshness="current",
                                        valid_at=prediction.target_at, retrieved_at=result["retrieved_at"], forecast=prediction)]
        elif name == "get_early_warning":
            with engine.connect() as connection:
                warning = visible_warning(connection, alert_id, official=bool(account and account.role == "official"))
            if warning is None:
                status, answer = "insufficient_evidence", "The specified early warning is unavailable."
            elif warning.category == "verified_report_anomaly":
                record = warning.evidence
                answer = (f"H3 cell {warning.cell_id} had {record['value']} distinct newly verified groups in the "
                          f"{warning.incident_category.replace('_', ' ')} category on {warning.occurred_at.date().isoformat()}. "
                          f"Score {record['score']:g} across {record['comparable_days']} comparable days. "
                          f"Recorded status {warning.status}. {record['limitation']}")
                sources = [CityEvidence(source="UrbanMind official verification", source_url="/reports/official/map",
                                        kind="reviewed", scope=f"H3 cell {warning.cell_id}",
                                        freshness="snapshot", valid_at=warning.occurred_at, retrieved_at=warning.created_at)]
                if inspection := record.get("inspection_context"):
                    if inspection.get("peak_priority") is not None:
                        answer += f" At screening, the highest available provisional priority was {inspection['peak_priority']:g}/100."
                    else:
                        answer += " Inspection priority was unavailable at screening."
                sources.extend(CityEvidence.model_validate(item) for item in record.get("facility_context", []))
            else:
                record = warning.evidence
                answer = (f"{record['station']} · {record['value']:g} {record['unit']} at {warning.occurred_at.isoformat()}. "
                          f"Anomaly score {record['score']:g} across {record['comparable_days']} comparable days. "
                          f"Recorded status {warning.status}. {record['limitation']}")
                period = record.get("averaging_period_minutes")
                answer += f" Verified averaging period: {period} minutes." if period else " Averaging period unavailable."
                sources = [CityEvidence(source=record["source"], source_url=record["source_url"], kind="measured",
                                        scope=record["station"], freshness="snapshot", valid_at=warning.occurred_at,
                                        retrieved_at=warning.created_at)]
                if daily := record.get("daily_reference"):
                    answer += (f" The complete 24-hour station average was {daily['value']:g} µg/m³. "
                               f"The CPCB 24-hour reference is {daily['reference']:g} µg/m³. These values provide screening context.")
                    sources.append(CityEvidence(source="CPCB National Ambient Air Quality Standards", source_url=daily["source_url"],
                                                kind="reference", scope="24-hour PM2.5 reference", freshness="snapshot"))
                if weather_context := record.get("weather"):
                    sources.extend(CityEvidence.model_validate(item) for item in weather_context)
                if forecast_context := record.get("forecast_context"):
                    sources.extend(CityEvidence.model_validate(item) for item in forecast_context)
                    answer += " The recorded CAMS forecast is separate model context for the pilot reference point."
            if sources and warning.evidence.get("baseline_mean") is not None:
                answer += (f" The recorded baseline mean was {warning.evidence['baseline_mean']:g} "
                           f"{warning.evidence.get('unit', 'groups')}.")
            if sources:
                if warning.status == "active" and warning.expires_at <= datetime.now(UTC):
                    answer += " The active review window has expired."
                if warning.status == "retracted":
                    answer += " The original observation is provided as alert history."
                if review := warning.evidence.get("recommended_review"):
                    answer += f"\n\n**Suggested review:** {review}"
            if sources and warning.category == "station_pm25_anomaly":
                actions.append(SetMapLayer(layer="station_observations"))
                try:
                    snapshot = pm25(city_id) if pm25 else None
                except HTTPException:
                    snapshot = None
                latest = next((station for station in snapshot["stations"]
                               if station["location_id"] == warning.station_id and station["valid_at"]
                               and station["valid_at"] > warning.occurred_at and station["status"] == "recent"),
                              None) if snapshot else None
                if latest and latest["concentration_ug_m3"] is not None:
                    answer += (f"\n\n**Later reading at the same station:** {latest['concentration_ug_m3']:g} "
                               f"{snapshot['unit']} at {latest['valid_at'].isoformat()}. This is a new observation "
                               "and does not determine the cause or update the alert status.")
                    sources.append(CityEvidence(source=snapshot["source"], source_url=latest["source_url"],
                                                kind="measured", scope=latest["name"], freshness="recent",
                                                valid_at=latest["valid_at"], retrieved_at=latest["retrieved_at"]))
                else:
                    answer += "\n\nA later fresh reading from this station is unavailable."
        elif name in ("simulate_maintenance", "draft_maintenance_ticket"):
            if name == "simulate_maintenance" and scenario_count is None:
                status, answer = "insufficient_evidence", "Specify how many top-priority incidents to simulate, from 1 to 25."
            elif name == "draft_maintenance_ticket" and incident_id is None:
                status, answer = "insufficient_evidence", "Select a verified incident in Official Maintenance to prepare a draft."
            else:
                if name == "simulate_maintenance":
                    result = save_scenario(engine, ScenarioInput(top_k=scenario_count, cell_id=cell_id), account.id)
                    scenario = ScenarioSummary.model_validate(result)
                    snapshot_at = result["snapshot_at"]
                    answer = (f"{result['baseline_count']} eligible incidents minus {result['selected_count']} assumed "
                              f"successful repairs leaves {result['remaining_count']} hypothetical unresolved incidents "
                              f"({result['reduction_percent']:g}% reduction).\n\n"
                              f"**Scenario** `{result['scenario_id']}` · {snapshot_at.isoformat()}\n\n"
                              f"**Selected incidents** {', '.join(result['selected_incident_ids'])}\n\n"
                              f"**Affected H3 cells** {', '.join(result['affected_cells']) or 'N/A'}\n\n"
                              f"{result['assumption']} {result['coverage']}")
                else:
                    with engine.connect() as connection:
                        connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                        connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
                        result = build_draft(connection, incident_id)
                    snapshot_at = datetime.now(UTC)
                    answer = (f"{result['category'].replace('_', ' ')} · "
                              f"priority {result['priority'] if result['priority'] is not None else 'N/A'}. "
                              f"{result['suggested_action']} {result['limitation']}")
                sources = [CityEvidence(source="UrbanMind official maintenance", source_url="/reports/official/maintenance",
                                        kind="simulated" if name == "simulate_maintenance" else "reviewed",
                                        scope="Verified unresolved canonical incidents", freshness="snapshot",
                                        retrieved_at=snapshot_at)]
        elif name == "get_my_reports":
            rows = read_rows(engine, OWN_REPORTS, city_id=city_id, account_id=account.id)
            answer = "\n".join(
                f"{str(row.id)} · {row.category.replace('_', ' ')} · {row.verification_status.replace('_', ' ')} "
                f"· submitted {row.submitted_at.isoformat()}" for row in rows
            ) or "No reports were found for your account in the Chandigarh pilot."
            sources = [CityEvidence(source="UrbanMind citizen reporting", source_url="/reports", kind="reported",
                                    scope="Your account · up to five latest submissions", freshness="snapshot",
                                    retrieved_at=datetime.now(UTC))]
        elif name == "search_incidents":
            filters = incident_filters or IncidentFilters()
            if filters.submitted_from and filters.submitted_before and filters.submitted_from >= filters.submitted_before:
                return tool_result(name, started, title, "Choose a submission range with the start before the end.",
                                   "insufficient_evidence")
            if filters.radius_m and not cell_id:
                return tool_result(name, started, title, "Select a pilot cell as the centre of the search.",
                                   "insufficient_evidence")
            scope = "Chandigarh pilot"
            if cell_id:
                known = read_rows(engine, CELLS, city_id=city_id, cell_id=cell_id, neighbours=False)
                if known:
                    scope = f"Selected H3 cell {cell_id}" if not neighbouring_cells else "Selected H3 cell and mapped neighbours"
                else:
                    return tool_result(name, started, title, "That cell is outside the loaded pilot grid.", "insufficient_evidence")
            if rank_cells:
                if filters.review != "verified":
                    return tool_result(name, started, title, "Hotspot ranking requires verified reports.",
                                       "insufficient_evidence")
                title = "Verified incident concentrations"
                params = {"cell_id": None, "city_id": city_id, "category": category, **filters.model_dump()}
                if cell_id:
                    rows = read_rows(engine, INCIDENT_COUNTS, cell_ids=[cell_id, *neighbouring_cells], **params)
                    rows = sorted((row for row in rows if row.groups), key=lambda row: (-row.groups, -row.reports, row.cell_id))[:5]
                else:
                    rows = read_rows(engine, HOTSPOT_COUNTS, **params)
                if rows:
                    ids = [row.cell_id for row in rows]
                    resolution = known[0].resolution if cell_id else 9
                    actions = [
                        CellMapAction(type="select_cell", resolution=resolution, cell_ids=ids[:1]),
                        CellMapAction(type="highlight_features", resolution=resolution, cell_ids=ids),
                        CellMapAction(type="fit_bounds", resolution=resolution, cell_ids=ids),
                    ]
            else:
                rows = read_rows(engine, INCIDENT_COUNTS, cell_id=None, city_id=city_id, category=category,
                                 cell_ids=[cell_id, *neighbouring_cells], **filters.model_dump())
            if category:
                scope = f"{scope} · {category.replace('_', ' ')}"
            counts = [
                f"{row.cell_id or 'Chandigarh pilot'} · {row.reports} {filters.review.replace('_', ' ')} "
                f"submissions in {row.groups} distinct groups."
                + (f" Highest available inspection priority: {row.peak_priority:g}/100." if row.peak_priority is not None
                   else " Inspection priority: N/A." if rank_cells else "")
                for row in rows
            ]
            if filters.min_priority is not None:
                scope += f" · minimum inspection priority {filters.min_priority:g}/100"
            if filters.submitted_from:
                scope += f" · submitted on or after {filters.submitted_from.isoformat()}"
            if filters.submitted_before:
                scope += f" · submitted before {filters.submitted_before.isoformat()}"
            answer = "\n".join(counts + [
                scope,
                *(["Up to five mapped cells ranked by distinct groups. Reporting coverage varies by cell. "
                   "A linked group can occur in more than one cell. Confirm current conditions through field review."] if rank_cells else []),
                *(["No mapped cells had matching records."] if rank_cells and not rows else []),
                "Counts cover UrbanMind records. Groups include linked incidents and unlinked reports.",
                *([f"Within {filters.radius_m} m of a representative point in each selected cell."] if filters.radius_m else []),
                *([f"Maintenance scope: {filters.maintenance}."] if filters.maintenance else []),
                *(
                    ["A linked incident can appear in multiple cells when verified submissions span cell boundaries."]
                    if neighbouring_cells else []
                ),
            ])
            sources = [CityEvidence(source="UrbanMind official verification", source_url="/reports/official",
                                    kind="reviewed" if filters.review == "verified" else "reported",
                                    scope=scope, freshness="snapshot",
                                    valid_at=max((row.latest_submission for row in rows if row.latest_submission), default=None),
                                    retrieved_at=datetime.now(UTC))]
        else:
            if cell_id and not read_rows(engine, CELLS, city_id=city_id, cell_id=cell_id, neighbours=False):
                return tool_result(name, started, title, "That cell is outside the loaded pilot grid.", "insufficient_evidence")
            filters = incident_filters or IncidentFilters()
            if filters.radius_m and not cell_id:
                return tool_result(name, started, title, "Select a pilot cell for the requested radius.", "insufficient_evidence")
            rows = read_rows(engine, FILTERED_PRIORITY, city_id=city_id, cell_id=None, category=category,
                             cell_ids=[cell_id, *neighbouring_cells], **filters.model_dump())
            entries = [
                f"- {row.category.replace('_', ' ')} · "
                f"{f'{row.score:g}/100' if row.score is not None else 'score N/A'} · "
                f"severity {row.severity or 'N/A'} · {row.unresolved_days:.1f} days unresolved · "
                f"facility evidence {row.facility_status.replace('_', ' ')}"
                + (f" at {row.facility_distance_m:g} m from the reviewed pin" if row.facility_distance_m is not None else "")
                + "\n  Points by component — "
                + ", ".join(f"{label} {value:.2f}/{maximum}" if value is not None else f"{label} N/A"
                            for label, value, maximum in (("severity", row.severity_points, 60),
                            ("facility proximity", row.facility_points, 25), ("unresolved time", row.duration_points, 15)))
                for row in rows
            ]
            answer = ("Provisional inspection ranking. Missing severity or facility evidence leaves the total unavailable.\n\n"
                      + "\n".join(entries)) if entries else "The Chandigarh inspection queue currently has no eligible reviewed entries."
            sources = [CityEvidence(source="UrbanMind official review", source_url="/reports/official/priority",
                                    kind="reviewed", scope=f"{cell_id or 'Chandigarh pilot'} · up to five priority entries",
                                    freshness="snapshot", retrieved_at=datetime.now(UTC),
                                    valid_at=max((row.reviewed_at for row in rows if row.reviewed_at), default=None))]
    except HTTPException as error:
        status = "insufficient_evidence" if error.status_code in (404, 422) else "unavailable"
        answer = str(error.detail)
    except LookupError:
        status, answer = "insufficient_evidence", "This location is outside the loaded Chandigarh pilot grid."
    except SQLAlchemyError:
        status, answer = "unavailable", "This data source is temporarily unavailable."
    except (TimeoutError, OSError, ValueError, KeyError, TypeError):
        status, answer = "unavailable", "This tool could not verify the source response."
    response = tool_result(name, started, title, answer, status, sources)
    response.map_actions = actions
    response.scenario = scenario
    return response


def run_geo_tool(name: GeoTool, engine: Engine, city_id: str, cell_id: CellId | None, *, fit: bool = False) -> ToolResult:
    started = perf_counter()
    title = "Neighbouring H3 cells" if name == "get_neighbouring_cells" else "Selected H3 cell"
    if cell_id is None:
        return tool_result(name, started, title, "Choose an H3 cell on the Chandigarh pilot map first.", "insufficient_evidence")
    neighbours = name == "get_neighbouring_cells"
    try:
        # The stored full same-resolution H3 polygons identify pilot neighbours even when their
        # rendered geometry is clipped. Allow for coordinate serialization round-off.
        rows = read_rows(engine, CELLS, city_id=city_id, cell_id=cell_id, neighbours=neighbours)
    except SQLAlchemyError:
        return tool_result(name, started, title, "The Chandigarh pilot grid is temporarily unavailable.", "unavailable")
    anchor = next((row for row in rows if row.h3_id == cell_id), None)
    if anchor is None:
        return tool_result(name, started, title, "That cell is outside the loaded pilot grid.", "insufficient_evidence")
    others = [row.h3_id for row in rows if row.h3_id != cell_id]
    coverage = "clipped at the pilot boundary" if anchor.is_partial else "fully within the pilot boundary"
    answer = (
        f"Cell {cell_id} has {len(others)} immediate neighbours in the pilot grid."
        if neighbours else
        f"Cell {cell_id} is at resolution {anchor.resolution}, {coverage}. Its mapped area is {anchor.area_km2} km²."
    )
    evidence = CityEvidence(source="OpenStreetMap Chandigarh boundary and UrbanMind H3 grid",
                            source_url="https://www.openstreetmap.org/relation/1942809",
                            kind="geospatial", freshness="snapshot",
                            scope=f"Approximate Chandigarh UT pilot boundary · snapshot {anchor.snapshot_date or 'N/A'}")
    result = tool_result(name, started, title, answer, "evidence_found", [evidence])
    result.map_actions = [CellMapAction(type="select_cell", resolution=anchor.resolution, cell_ids=[cell_id])]
    if neighbours and others:
        result.map_actions.append(CellMapAction(type="highlight_features", resolution=anchor.resolution, cell_ids=others))
    if fit:
        result.map_actions.append(CellMapAction(type="fit_bounds", resolution=anchor.resolution, cell_ids=[cell_id, *others]))
    return result


def tool_result(name: ToolName, started: float, title: str, answer: str, status: ToolStatus,
                evidence: list[CityEvidence] | None = None) -> ToolResult:
    elapsed = perf_counter() - started
    return ToolResult(tool=ToolExecution(name=name, status=status, searches=1,
                                        started_at=datetime.now(UTC) - timedelta(seconds=elapsed),
                                        duration_ms=round(elapsed * 1000)),
                      title=title, answer=answer, evidence=evidence or [])


def report_tracking(engine: Engine, account: ReportAccount | None, report_id: UUID) -> tuple[ToolResult, CellId | None]:
    started = perf_counter()
    title = "Report tracking"
    if account:
        try:
            rows = read_rows(engine, text("""
                SELECT r.category,r.verification_status,r.submitted_at,c.h3_id,t.status AS maintenance_status,
                       f.decision AS feedback_review, f.submitted_at IS NOT NULL AS feedback_received
                FROM citizen_reports r
                LEFT JOIN geo_cells c ON c.city_id=r.city_id AND c.h3_id=r.h3_id AND c.resolution=9
                LEFT JOIN maintenance_tasks t ON t.incident_id=r.incident_id AND r.verification_status='verified'
                LEFT JOIN LATERAL (
                    SELECT decision,submitted_at FROM maintenance_feedback WHERE report_id=r.id AND task_id=t.id
                    ORDER BY closure_version DESC LIMIT 1
                ) f ON true
                WHERE r.id=:id AND r.city_id='IN-CH' AND r.status='submitted' AND (:official OR r.user_id=:actor)
            """), id=report_id, official=account.role == "official", actor=account.id)
        except SQLAlchemyError:
            return tool_result("get_report_tracking", started, title, "Report tracking is unavailable.", "unavailable"), None
        if rows:
            row = rows[0]
            answer = "\n".join((
                f"- Category: {(row.category or 'unclassified').replace('_', ' ')}",
                f"- Review: {row.verification_status.replace('_', ' ')}",
                f"- Maintenance: {(row.maintenance_status or 'N/A').replace('_', ' ')}",
                f"- Citizen feedback: {row.feedback_review or ('awaiting review' if row.feedback_received else 'N/A')}",
                f"- Pilot H3 cell: {row.h3_id or 'N/A'}",
            ))
            source = CityEvidence(source="UrbanMind report tracking", source_url="/reports", kind="reported",
                                  scope="Authorized report status", freshness="snapshot", valid_at=row.submitted_at,
                                  retrieved_at=datetime.now(UTC))
            return tool_result("get_report_tracking", started, title, answer, "evidence_found", [source]), row.h3_id
    return tool_result("get_report_tracking", started, title, "The report is unavailable for this account.", "restricted"), None
