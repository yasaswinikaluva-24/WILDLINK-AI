"""Pydantic schemas for manual wildlife incident management and geospatial analytics."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.risk_prediction import RiskPredictResponse

IncidentType = Literal[
    "confirmed_collision",
    "wildlife_sighting",
    "roadside_detection",
    "unverified_community_report",
]
IncidentStatus = Literal["submitted", "under_review", "verified", "rejected"]
ReporterRole = Literal["ranger", "researcher", "traffic_authority", "community", "anonymous"]


def _normalize_species(value: str | None) -> str:
    if not value or not value.strip():
        return "unknown"
    cleaned = value.strip().lower().replace(" ", "_")
    if len(cleaned) > 64:
        raise ValueError("Species name must be 64 characters or fewer.")
    return cleaned


def _validate_incident_datetime(value: datetime) -> datetime:
    dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    now_utc = datetime.now(timezone.utc)
    if dt > now_utc + timedelta(days=1):
        raise ValueError("Incident date/time cannot be more than 24 hours in the future.")
    if dt.year < 1990:
        raise ValueError("Incident year must be 1990 or later.")
    return dt


class IncidentCreate(BaseModel):
    """Payload for submitting a manual wildlife incident or sighting report."""

    species: str | None = Field(default="unknown", max_length=64)
    incident_at: datetime
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    road_segment_id: int | None = Field(default=None, ge=1)
    incident_type: IncidentType
    animal_count: int = Field(default=1, ge=1, le=500)
    description: str | None = Field(default=None, max_length=2000)
    evidence_references: list[str] = Field(default_factory=list, max_length=10)
    reporter_name: str | None = Field(default=None, max_length=100)
    reporter_role: ReporterRole = "community"
    continent_code: str | None = Field(default=None, max_length=8)
    country_code: str | None = Field(default=None, max_length=8)
    admin_region: str | None = Field(default=None, max_length=120)
    district_name: str | None = Field(default=None, max_length=120)
    park_name: str | None = Field(default=None, max_length=150)
    geographic_region_id: int | None = Field(default=None, ge=1)
    provenance_url: str | None = Field(default=None, max_length=400)
    data_license: str | None = Field(default=None, max_length=120)
    is_synthetic: bool = False
    data_source: str = Field(default="manual_incident_report", max_length=64)

    @field_validator("species", mode="before")
    @classmethod
    def clean_species(cls, value: str | None) -> str:
        return _normalize_species(value)

    @field_validator("incident_at")
    @classmethod
    def check_incident_at(cls, value: datetime) -> datetime:
        return _validate_incident_datetime(value)

    @field_validator("evidence_references")
    @classmethod
    def clean_evidence(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in items:
            stripped = item.strip()
            if stripped:
                if len(stripped) > 255:
                    raise ValueError("Each evidence reference must be 255 characters or fewer.")
                cleaned.append(stripped)
        return cleaned


class IncidentUpdate(BaseModel):
    """Payload for editing an existing incident's factual fields prior to final closure."""

    species: str | None = Field(default=None, max_length=64)
    incident_at: datetime | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    road_segment_id: int | None = Field(default=None, ge=1)
    incident_type: IncidentType | None = None
    animal_count: int | None = Field(default=None, ge=1, le=500)
    description: str | None = Field(default=None, max_length=2000)
    evidence_references: list[str] | None = Field(default=None, max_length=10)
    continent_code: str | None = Field(default=None, max_length=8)
    country_code: str | None = Field(default=None, max_length=8)
    admin_region: str | None = Field(default=None, max_length=120)
    district_name: str | None = Field(default=None, max_length=120)
    park_name: str | None = Field(default=None, max_length=150)
    provenance_url: str | None = Field(default=None, max_length=400)
    data_license: str | None = Field(default=None, max_length=120)

    @field_validator("species", mode="before")
    @classmethod
    def clean_species(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_species(value)

    @field_validator("incident_at")
    @classmethod
    def check_incident_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_incident_datetime(value)


class IncidentReviewRequest(BaseModel):
    """Payload for reviewing and transitioning an incident's verification status."""

    status: Literal["under_review", "verified", "rejected"]
    reviewed_by: str = Field(..., min_length=2, max_length=100)
    review_notes: str | None = Field(default=None, max_length=1000)
    clear_duplicate_flag: bool = False


class IncidentRead(BaseModel):
    """Serialized wildlife incident record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    road_segment_id: int | None = None
    incident_type: IncidentType
    status: IncidentStatus
    species: str
    animal_count: int
    incident_at: datetime
    latitude: float
    longitude: float
    description: str | None = None
    evidence_references: list[str] = Field(
        default_factory=list, validation_alias="evidence_references_json"
    )
    reporter_name: str | None = None
    reporter_role: ReporterRole
    is_flagged_duplicate: bool
    possible_duplicate_of_id: int | None = None
    duplicate_flag_reason: str | None = None
    reviewed_by: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    counted_in_history: bool
    continent_code: str | None = None
    country_code: str | None = None
    admin_region: str | None = None
    district_name: str | None = None
    park_name: str | None = None
    geographic_region_id: int | None = None
    provenance_url: str | None = None
    data_license: str | None = None
    is_synthetic: bool
    data_source: str
    created_at: datetime
    updated_at: datetime

    @field_validator("evidence_references", mode="before")
    @classmethod
    def parse_evidence(cls, value: str | list[str] | None) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return json.loads(value)
        return value


class IncidentCreateResponse(BaseModel):
    """Response returned after submitting a manual incident report."""

    incident: IncidentRead
    duplicate_warning: str | None = None
    message: str


class IncidentReviewResponse(BaseModel):
    """Response returned after reviewing an incident, with optional Module 2 risk update."""

    incident: IncidentRead
    risk_update: RiskPredictResponse | None = None
    risk_integration_note: str


class IncidentListResponse(BaseModel):
    """Paginated list of wildlife incident reports."""

    total: int
    limit: int
    offset: int
    items: list[IncidentRead]


class SegmentIncidentCount(BaseModel):
    """Incident breakdown per monitored road segment."""

    road_segment_id: int
    code: str
    name: str
    corridor_name: str
    continent_code: str | None = None
    country_code: str | None = None
    admin_region: str | None = None
    geometry: list[list[float]]
    total_incidents: int
    verified_incidents: int
    confirmed_collisions_verified: int
    unverified_or_pending: int
    synthetic_incidents: int
    baseline_historical_count: int


class SpeciesDistributionItem(BaseModel):
    """Species-level incident summary."""

    species: str
    incident_count: int
    total_animals: int
    verified_count: int
    confirmed_collision_count: int


class HotspotCluster(BaseModel):
    """Historical spatial hotspot cluster derived from reported coordinates."""

    cluster_id: int
    center_lat: float
    center_lng: float
    radius_meters: float
    incident_count: int
    verified_count: int
    confirmed_collision_count: int
    species_breakdown: dict[str, int]
    nearest_road_segment_id: int | None = None
    nearest_road_segment_code: str | None = None
    contains_synthetic_data: bool
    hotspot_note: str


class IncidentTrendBucket(BaseModel):
    """Time-bucketed incident counts for trend charts."""

    period: str
    total_incidents: int
    verified_incidents: int
    confirmed_collisions: int
    sightings_and_detections: int


class GeospatialHotspotsResponse(BaseModel):
    """Geospatial hotspots and road-segment incident counts."""

    include_unverified: bool
    include_synthetic: bool
    cluster_radius_meters: float
    segment_counts: list[SegmentIncidentCount]
    hotspots: list[HotspotCluster]
    limitations: list[str]


class IncidentTrendsResponse(BaseModel):
    """Temporal trends and species distribution analytics."""

    granularity: Literal["day", "week", "month"]
    include_unverified: bool
    include_synthetic: bool
    trends: list[IncidentTrendBucket]
    time_of_day_distribution: dict[str, int]
    species_distribution: list[SpeciesDistributionItem]
    limitations: list[str]


class AnalyticsSummaryResponse(BaseModel):
    """Dashboard-ready analytical summary across incidents, species, hotspots, and trends."""

    total_incidents: int
    real_incidents: int
    synthetic_incidents: int
    flagged_duplicates: int
    status_breakdown: dict[str, int]
    incident_type_breakdown: dict[str, int]
    road_segment_counts: list[SegmentIncidentCount]
    species_distribution: list[SpeciesDistributionItem]
    top_hotspots: list[HotspotCluster]
    recent_trends: list[IncidentTrendBucket]
    countries_covered: int = 0
    continents_covered: int = 0
    verified_real_incidents: int = 0
    unverified_incidents: int = 0
    limitations: list[str]
