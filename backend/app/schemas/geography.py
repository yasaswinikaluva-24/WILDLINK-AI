"""Pydantic schemas for global geographic hierarchy, species catalogue, and lawful dataset registry."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

GeographyLevel = Literal[
    "world",
    "continent",
    "country",
    "admin_region",
    "district",
    "park_reserve",
    "corridor",
]


class GeographicRegionRead(BaseModel):
    """Serialized node in WILDLINK AI's flexible global geographic hierarchy."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    level: str
    code: str
    name: str
    continent_code: str | None = None
    country_code: str | None = None
    iso_alpha2: str | None = None
    iso_alpha3: str | None = None
    admin_region_type: str | None = None
    parent_id: int | None = None
    center_lat: float | None = None
    center_lng: float | None = None
    bbox: list[float] | None = None
    source_name: str
    source_url: str | None = None
    source_license: str
    is_synthetic: bool


class ContinentSummaryRead(BaseModel):
    """Continent-level summary combining boundary coverage and platform telemetry."""

    continent_code: str
    name: str
    country_count: int
    countries_with_corridors: int
    countries_with_verified_incidents: int
    road_segment_count: int
    verified_incident_count: int
    unverified_incident_count: int
    synthetic_incident_count: int
    detection_count: int


class CountrySummaryRead(BaseModel):
    """Country-level metadata (ISO 3166-1) and coverage telemetry."""

    iso_alpha2: str | None = None
    iso_alpha3: str
    name: str
    continent_code: str
    continent_name: str
    subregion: str | None = None
    center_lat: float | None = None
    center_lng: float | None = None
    bbox: list[float] | None = None
    road_segment_count: int = 0
    verified_incident_count: int = 0
    unverified_incident_count: int = 0
    synthetic_incident_count: int = 0
    detection_count: int = 0
    source_name: str
    source_license: str


class CascadingFilterOptionsResponse(BaseModel):
    """Cascading filter options backed by persisted geographic nodes, corridors, and species."""

    continents: list[dict[str, str]]
    countries: list[dict[str, Any]]
    admin_regions: list[dict[str, Any]]
    districts: list[dict[str, Any]]
    parks: list[dict[str, Any]]
    corridors: list[dict[str, Any]]
    species: list[dict[str, Any]]


class GlobalCoverageResponse(BaseModel):
    """Explicit global coverage indicators distinguishing real, unverified, and synthetic telemetry."""

    total_reference_countries: int
    countries_with_corridors: int
    countries_with_real_verified_incidents: int
    countries_with_unverified_reports: int
    countries_with_detections: int
    countries_synthetic_only: int
    continents_with_corridors: int
    total_road_segments: int
    synthetic_road_segments: int
    real_road_segments: int
    verified_real_incidents: int
    unverified_real_reports: int
    synthetic_incidents: int
    total_detections: int
    boundary_source_name: str
    boundary_source_license: str
    coverage_limitations: list[str]


class BoundaryFeatureCollectionResponse(BaseModel):
    """GeoJSON FeatureCollection of global country boundaries with full source provenance."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    source_name: str
    source_url: str
    source_license: str
    limitations: list[str]
    feature_count: int
    features: list[dict[str, Any]]


class SpeciesCatalogueItem(BaseModel):
    """Global wildlife species profile with honest YOLO COCO capability disclosure."""

    species_code: str
    common_name: str
    scientific_name: str
    continents: list[str]
    example_regions: list[str]
    hazard_weight: float
    size_group: str
    yolo_coco_supported: bool
    yolo_class_alias: str | None = None
    detection_notes: str


class SpeciesCatalogueResponse(BaseModel):
    """Global species catalogue with explicit YOLO model scope limitations."""

    total: int
    active_yolo_model: str
    yolo_coco_supported_count: int
    items: list[SpeciesCatalogueItem]
    limitations: list[str]


class DatasetSourceRead(BaseModel):
    """Serialized registered dataset/connector metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    source_key: str
    source_name: str
    category: str
    source_url: str | None = None
    license_name: str
    coverage_scope: str
    verification_policy: str
    provenance_notes: str
    limitations: str
    connector_status: str
    last_retrieved_at: datetime | None = None
    record_count: int


class DatasetImportValidationRequest(BaseModel):
    """Dry-run or structured import payload for lawful incident CSV/JSON records."""

    source_key: str = Field(..., min_length=2, max_length=64)
    source_url: str | None = Field(default=None, max_length=400)
    license_name: str = Field(..., min_length=2, max_length=120)
    license_confirmed: bool = False
    dry_run: bool = True
    verify_as_official: bool = False
    imported_by: str = Field(default="operator", min_length=2, max_length=100)
    records: list[dict[str, Any]] = Field(default_factory=list, max_length=250)


class DatasetImportValidationResponse(BaseModel):
    """Result of dry-run validation or lawful ingestion into WILDLINK AI."""

    source_key: str
    status: str
    dry_run: bool
    records_processed: int
    records_imported: int
    records_rejected: int
    rejection_reasons: list[str]
    verification_note: str
    limitations: list[str]
