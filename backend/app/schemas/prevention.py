"""Pydantic schemas for Module 6 prevention intelligence recommendations."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PriorityLevel = Literal["Low", "Moderate", "High", "Critical"]
RecommendationStatus = Literal[
    "proposed",
    "under_review",
    "approved",
    "implemented",
    "dismissed",
]
EvidenceTier = Literal[
    "verified_historical",
    "mixed_verified_and_model",
    "unverified_reports_only",
    "synthetic_or_model_only",
    "insufficient_evidence",
]


class SupportingEvidence(BaseModel):
    """Structured provenance & telemetry supporting a prevention recommendation."""

    evidence_tier: EvidenceTier
    verified_real_collisions: int = 0
    verified_real_sightings: int = 0
    verified_synthetic_incidents: int = 0
    unverified_reports: int = 0
    real_detections: int = 0
    synthetic_detections: int = 0
    hotspot_clusters_near_segment: int = 0
    latest_risk_score: float | None = None
    latest_risk_category: str | None = None
    is_synthetic_risk_model: bool = True
    observed_species: list[str] = Field(default_factory=list)
    low_light_event_count: int = 0
    data_sources: list[str] = Field(default_factory=list)


class PreventionRecommendationRead(BaseModel):
    """Serialized prevention recommendation returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    road_segment_id: int
    road_segment_code: str | None = None
    road_segment_name: str | None = None
    continent_code: str | None = None
    country_code: str | None = None
    admin_region: str | None = None
    district_name: str | None = None
    park_name: str | None = None
    intervention_code: str
    category: str
    title: str
    description: str
    reason: str
    supporting_evidence: dict[str, Any] = Field(
        default_factory=dict, validation_alias="supporting_evidence_json"
    )
    priority: PriorityLevel
    suggested_next_action: str
    limitations: list[str] = Field(
        default_factory=list, validation_alias="limitations_json"
    )
    requires_human_review: bool
    evidence_tier: EvidenceTier
    is_synthetic_basis: bool
    status: RecommendationStatus
    reviewed_by: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    analysis_runs: int
    last_analyzed_at: datetime
    created_at: datetime
    updated_at: datetime

    @field_validator("supporting_evidence", mode="before")
    @classmethod
    def parse_evidence(cls, value: str | dict[str, Any]) -> dict[str, Any]:
        if isinstance(value, str):
            return json.loads(value)
        return value

    @field_validator("limitations", mode="before")
    @classmethod
    def parse_limitations(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return json.loads(value)
        return value


class PreventionListResponse(BaseModel):
    """Paginated prevention recommendation listing."""

    total: int
    limit: int
    offset: int
    items: list[PreventionRecommendationRead]


class PreventionAnalyzeResponse(BaseModel):
    """Result returned after running rule-based prevention analysis on a road segment."""

    road_segment_id: int
    road_segment_code: str
    road_segment_name: str
    evidence_summary: SupportingEvidence
    created_count: int
    updated_count: int
    skipped_dismissed_count: int
    recommendations: list[PreventionRecommendationRead]
    limitations: list[str]


class PreventionStatusUpdateRequest(BaseModel):
    """Payload for updating human-review status of a prevention recommendation."""

    status: RecommendationStatus
    reviewed_by: str = Field(..., min_length=2, max_length=100)
    review_notes: str | None = Field(default=None, max_length=1000)


class PreventionSummaryResponse(BaseModel):
    """Aggregated prevention recommendation statistics for dashboard visualization."""

    total_recommendations: int
    segments_with_recommendations: int
    verified_evidence_backed_count: int
    synthetic_or_model_only_count: int
    unverified_only_count: int
    insufficient_evidence_count: int
    pending_human_review_count: int
    priority_breakdown: dict[str, int]
    status_breakdown: dict[str, int]
    category_breakdown: dict[str, int]
    evidence_tier_breakdown: dict[str, int]
    limitations: list[str]
