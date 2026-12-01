"""Pydantic schemas for collision risk predictions."""

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RiskLevel = Literal["low", "medium", "moderate", "high", "critical"]
RiskCategory = Literal["Low", "Moderate", "High", "Critical"]
WeatherCondition = Literal["clear", "rain", "fog", "storm", "unknown"]
TimeOfDay = Literal["dawn", "day", "dusk", "night", "unknown"]
TrafficVolumeLevel = Literal["low", "moderate", "high", "unknown"]


class RiskPredictionBase(BaseModel):
    """Shared attributes for collision risk predictions."""

    road_segment_id: int = Field(..., ge=1)
    detection_id: int | None = Field(default=None, ge=1)
    risk_score: float = Field(..., ge=0.0, le=1.0)
    risk_level: RiskLevel
    weather_condition: str | None = Field(default=None, max_length=32)
    time_of_day: str | None = Field(default=None, max_length=32)
    visibility_meters: int | None = Field(default=None, ge=0)
    model_version: str = Field(default="unassigned", max_length=64)
    is_synthetic: bool = True
    data_source: str = Field(default="synthetic_dev_seed", max_length=64)


class RiskPredictionCreate(RiskPredictionBase):
    """Payload for creating a risk prediction record."""

    contributing_factors: list[str] | dict[str, Any] | None = None


class RiskPredictionRead(RiskPredictionBase):
    """Serialized risk prediction returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    contributing_factors: list[str] | dict[str, Any] | None = Field(
        default=None, validation_alias="contributing_factors_json"
    )
    predicted_at: datetime

    @field_validator("contributing_factors", mode="before")
    @classmethod
    def parse_factors(
        cls, value: str | list[str] | dict[str, Any] | None
    ) -> list[str] | dict[str, Any] | None:
        """Decode stored JSON contributing factors if present."""
        if isinstance(value, str):
            return json.loads(value)
        return value


class RiskPredictRequest(BaseModel):
    """Input payload for road-segment collision risk estimation."""

    road_segment_id: int = Field(..., ge=1)
    detection_id: int | None = Field(default=None, ge=1)
    weather_condition: WeatherCondition | None = None
    time_of_day: TimeOfDay | None = None
    visibility_meters: int | None = Field(default=None, ge=0, le=50000)
    traffic_volume_level: TrafficVolumeLevel | None = None
    species: str | None = Field(default=None, min_length=1, max_length=64)
    animal_count: int | None = Field(default=None, ge=0, le=500)
    observed_at: datetime | None = None
    persist: bool = True


class RiskPredictResponse(BaseModel):
    """Structured collision risk estimation output."""

    prediction_id: int | None = None
    road_segment_id: int
    road_segment_code: str
    road_segment_name: str
    risk_score: float = Field(..., ge=0.0, le=1.0)
    risk_category: RiskCategory
    contributing_factors: list[str]
    model_version: str
    data_source: str
    is_synthetic_model: bool
    prediction_limitations: list[str]
    missing_or_defaulted_inputs: list[str]
    predicted_at: datetime


class RoadSegmentRiskRead(BaseModel):
    """Road segment summary enriched with its latest or baseline risk estimation."""

    road_segment_id: int
    code: str
    name: str
    corridor_name: str
    geometry: list[list[float]]
    speed_limit_kmh: int
    habitat_type: str
    baseline_risk_level: str
    historical_incident_count: int
    continent_code: str | None = None
    country_code: str | None = None
    admin_region: str | None = None
    district_name: str | None = None
    park_name: str | None = None
    prediction_id: int | None = None
    risk_score: float = Field(..., ge=0.0, le=1.0)
    risk_category: RiskCategory
    contributing_factors: list[str]
    model_version: str
    data_source: str
    is_synthetic_model: bool
    prediction_limitations: list[str]
    prediction_source: Literal["stored_prediction", "on_demand_baseline_inference"]
    predicted_at: datetime
