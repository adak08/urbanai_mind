"""Reports application logic."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, field_validator, model_validator
from backend.src.schemas.incidents import IncidentEvent

Category = Literal[
    "pothole", "damaged_footpath", "missing_curb_ramp", "pedestrian_obstacle",
    "garbage", "waterlogging", "broken_streetlight", "other",
]


class ConfirmedPin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    latitude: Annotated[float, Field(ge=-90, le=90)]
    longitude: Annotated[float, Field(ge=-180, le=180)]
    confirmed: Literal[True]
    source: Literal["manual_pin", "gps"] = "manual_pin"
    accuracy_m: Annotated[FiniteFloat, Field(ge=0)] | None = None

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_explicit_confirmation(cls, value: object) -> Literal[True]:
        if value is not True:
            raise ValueError("Confirm the incident pin explicitly.")
        return True

    @model_validator(mode="after")
    def check_source(self):
        if (self.source == "gps") != (self.accuracy_m is not None):
            raise ValueError("GPS pins require device accuracy. Manual pins omit it.")
        return self


class NewReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    category: Category | None = None
    observed_at: AwareDatetime | None = None
    location: ConfirmedPin | None = None

    @field_validator("description")
    @classmethod
    def reject_null_bytes(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Description contains an invalid character.")
        return value

    @field_validator("observed_at")
    @classmethod
    def normalize_observation_time(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            value = value.astimezone(UTC)
            if value > datetime.now(UTC):
                raise ValueError("Observation time cannot be in the future.")
        return value


class ReportLocation(BaseModel):
    latitude: float
    longitude: float
    source: Literal["manual_pin", "gps"]


class FeedbackStatus(BaseModel):
    closure_version: int
    outcome: Literal["resolved", "still_present"]
    decision: Literal["reviewed", "reopened"] | None
    submitted_at: AwareDatetime


class ReportMaintenance(BaseModel):
    status: Literal["assigned", "in_progress", "resolution_pending", "closed", "reopened"]
    version: int
    updated_at: AwareDatetime
    feedback: FeedbackStatus | None


class Report(BaseModel):
    id: UUID
    city_id: Literal["IN-CH"]
    description: str
    category: Category | None
    submitted_at: AwareDatetime
    observed_at: AwareDatetime | None
    h3_id: str | None
    status: str
    verification_status: str
    privacy_status: str
    location_accuracy_m: float | None
    location: ReportLocation | None
    has_photo: bool
    review_reason: str | None
    maintenance: ReportMaintenance | None = None


class IncidentReport(Report):
    incident_id: UUID | None
    incident_version: int


class TextSimilarity(BaseModel):
    method: Literal["infrastructure_concepts_v1"]
    score: Annotated[float, Field(ge=0, le=1)] | None
    shared_concepts: list[str]


class EmbeddingSimilarity(BaseModel):
    model_version: str
    cosine: Annotated[float, Field(ge=-1, le=1)]


class NearbyReport(IncidentReport):
    distance_m: float
    similarity: TextSimilarity
    embedding: EmbeddingSimilarity | None = None


class NearbyReportPage(BaseModel):
    report: IncidentReport
    eligibility: Literal["eligible", "missing_pin", "missing_category", "inactive"]
    radius_m: int
    candidates: list[NearbyReport]
    recent_incident_events: list[IncidentEvent]


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_status: Literal["unverified", "needs_information"]
    decision: Literal["needs_information", "verified", "rejected"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Reason contains an invalid character.")
        return value
