"""Pydantic schemas for wildlife detections and manual incident reports."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.risk_prediction import RiskPredictResponse

DetectionSourceType = Literal["image_upload", "manual_report", "historical_record"]


class DetectionBase(BaseModel):
    """Shared attributes for wildlife detections and manual reports."""

    source_type: DetectionSourceType = "image_upload"
    camera_id: int | None = Field(default=None, ge=1)
    road_segment_id: int = Field(..., ge=1)
    species: str = Field(..., min_length=1, max_length=64)
    animal_count: int = Field(default=1, ge=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    image_path: str | None = Field(default=None, max_length=255)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    notes: str | None = None
    reported_by: str | None = Field(default=None, max_length=100)
    observed_at: datetime | None = None
    continent_code: str | None = Field(default=None, max_length=8)
    country_code: str | None = Field(default=None, max_length=8)
    admin_region: str | None = Field(default=None, max_length=120)
    district_name: str | None = Field(default=None, max_length=120)
    park_name: str | None = Field(default=None, max_length=150)
    is_synthetic: bool = True
    data_source: str = Field(default="synthetic_dev_seed", max_length=64)


class DetectionCreate(DetectionBase):
    """Payload for recording a wildlife detection or manual incident report."""

    bbox: list[Any] | None = None


class DetectionRead(DetectionBase):
    """Serialized detection record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    bbox: list[Any] | None = Field(default=None, validation_alias="bbox_json")
    observed_at: datetime
    created_at: datetime

    @field_validator("bbox", mode="before")
    @classmethod
    def parse_bbox(cls, value: str | list[Any] | None) -> list[Any] | None:
        """Decode stored JSON bounding-box payload if present."""
        if isinstance(value, str):
            return json.loads(value)
        return value


class SpeciesCandidateRead(BaseModel):
    """Top candidate species score produced by Stage 2 taxonomic classification."""

    species_code: str
    display_name: str
    scientific_name: str
    confidence: float = Field(..., ge=0.0, le=1.0)


class DetectedObjectRead(BaseModel):
    """Single detected animal instance returned by multi-stage wildlife detection."""

    raw_class_name: str
    mapped_species: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox: list[float] = Field(..., min_length=4, max_length=4)
    is_supported_class: bool
    display_species_name: str | None = None
    scientific_name: str | None = None
    localization_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    species_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    identification_status: str = "identified"
    face_bbox: list[float] | None = None
    top_candidates: list[SpeciesCandidateRead] = Field(default_factory=list)
    uncertainty_reason: str | None = None
    is_illustration: bool = False
    quality_warnings: list[str] = Field(default_factory=list)


class GeneratedAlertSummary(BaseModel):
    """Summary of an alert triggered from an automated detection."""

    alert_id: int
    severity: str
    title: str
    message: str
    status: str
    is_verified_collision_incident: bool = False
    created_at: datetime


class DetectionUploadResponse(BaseModel):
    """Response returned after validating, storing, and running multi-stage wildlife analysis."""

    image_filename: str
    image_width: int
    image_height: int
    camera_id: int | None = None
    road_segment_id: int | None = None
    confidence_threshold: float
    total_animals_detected: int
    detected_objects: list[DetectedObjectRead]
    stored_detection_ids: list[int]
    ignored_non_animal_classes: list[str]
    unsupported_classes_seen: list[str]
    model_name: str
    model_type: str
    stage1_model_name: str | None = None
    stage2_model_name: str | None = None
    model_version: str = "multistage_yoloe_bioclip_v1"
    is_illustration_detected: bool = False
    illustration_confidence: float = 0.0
    image_quality: dict[str, Any] = Field(default_factory=dict)
    pipeline_stage_summary: str = ""
    supported_classes: list[str]
    detection_limitations: list[str]
    risk_assessment: RiskPredictResponse | None = None
    risk_integration_note: str
    generated_alert: GeneratedAlertSummary | None = None
    message: str


class DetectionHistoryItem(BaseModel):
    """Safe detection history entry avoiding internal server filesystem path exposure."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    source_type: DetectionSourceType
    camera_id: int | None = None
    road_segment_id: int
    species: str
    animal_count: int
    confidence: float | None = None
    bbox: list[Any] | None = Field(default=None, validation_alias="bbox_json")
    image_filename: str | None = Field(default=None, validation_alias="image_path")
    latitude: float | None = None
    longitude: float | None = None
    notes: str | None = None
    reported_by: str | None = None
    observed_at: datetime
    continent_code: str | None = None
    country_code: str | None = None
    admin_region: str | None = None
    district_name: str | None = None
    park_name: str | None = None
    is_synthetic: bool
    data_source: str
    created_at: datetime

    @field_validator("bbox", mode="before")
    @classmethod
    def parse_history_bbox(cls, value: str | list[Any] | None) -> list[Any] | None:
        if isinstance(value, str):
            return json.loads(value)
        return value

    @field_validator("image_filename", mode="before")
    @classmethod
    def strip_server_path(cls, value: str | None) -> str | None:
        if not value:
            return None
        return Path(value).name


class DetectionHistoryResponse(BaseModel):
    """Paginated detection history response."""

    total: int
    limit: int
    offset: int
    items: list[DetectionHistoryItem]
