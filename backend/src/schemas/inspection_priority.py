"""Inspection priority application logic."""

from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

Severity = Literal["low", "moderate", "high"]


FacilityStatus = Literal["unknown", "identified", "none_within_500m"]


EvidenceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$")]


class InspectionReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity
    reason: EvidenceText
    facility_status: FacilityStatus
    facility_name: EvidenceText | None = None
    facility_latitude: Annotated[float, Field(strict=True, ge=-90, le=90)] | None = None
    facility_longitude: Annotated[float, Field(strict=True, ge=-180, le=180)] | None = None
    facility_source: EvidenceText | None = None

    @model_validator(mode="after")
    def check_facility_evidence(self):
        point_fields = (self.facility_name, self.facility_latitude, self.facility_longitude)
        if self.facility_status == "identified":
            if not self.facility_source or any(value is None for value in point_fields):
                raise ValueError("Provide the facility name, coordinates and evidence source.")
        elif any(value is not None for value in point_fields) or (
            (self.facility_status == "unknown") != (self.facility_source is None)
        ):
            raise ValueError("Provide only the coverage source for a reviewed absence.")
        return self


class InspectionPriority(BaseModel):
    incident_id: UUID | None
    report_id: UUID
    category: str
    score: float | None
    first_reported_at: AwareDatetime
    unresolved_days: float
    severity: Severity | None
    reason: str | None
    reviewed_at: AwareDatetime | None
    official_id: UUID | None
    facility_status: FacilityStatus
    facility_name: str | None
    facility_source: str | None
    facility_distance_m: float | None
