"""Pydantic schemas for wildlife road segments."""

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RiskLevel = Literal["low", "medium", "high", "critical"]


class RoadSegmentBase(BaseModel):
    """Shared attributes for road segments."""

    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=150)
    corridor_name: str = Field(..., min_length=2, max_length=150)
    start_lat: float = Field(..., ge=-90.0, le=90.0)
    start_lng: float = Field(..., ge=-180.0, le=180.0)
    end_lat: float = Field(..., ge=-90.0, le=90.0)
    end_lng: float = Field(..., ge=-180.0, le=180.0)
    speed_limit_kmh: int = Field(default=60, ge=10, le=160)
    habitat_type: str = Field(default="forest_corridor", max_length=64)
    baseline_risk_level: RiskLevel = "low"
    historical_incident_count: int = Field(default=0, ge=0)
    continent_code: str | None = Field(default=None, max_length=8)
    country_code: str | None = Field(default=None, max_length=8)
    admin_region: str | None = Field(default=None, max_length=120)
    district_name: str | None = Field(default=None, max_length=120)
    park_name: str | None = Field(default=None, max_length=150)
    geographic_region_id: int | None = None
    is_synthetic: bool = True
    data_source: str = Field(default="synthetic_dev_seed", max_length=64)


class RoadSegmentCreate(RoadSegmentBase):
    """Payload for creating a road segment."""

    geometry: list[list[float]] = Field(..., min_length=2)


class RoadSegmentRead(RoadSegmentBase):
    """Serialized road segment returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    geometry: list[list[float]] = Field(default_factory=list, validation_alias="geometry_json")
    created_at: datetime

    @field_validator("geometry", mode="before")
    @classmethod
    def parse_geometry(cls, value: str | list[list[float]]) -> list[list[float]]:
        """Decode stored JSON polyline coordinates into [lat, lng] pairs."""
        if isinstance(value, str):
            return json.loads(value)
        return value
