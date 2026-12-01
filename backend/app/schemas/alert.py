"""Pydantic schemas for collision prevention alerts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AlertSeverity = Literal["low", "medium", "high", "critical"]
AlertStatus = Literal["active", "acknowledged", "resolved"]


class AlertBase(BaseModel):
    """Shared attributes for collision alerts."""

    road_segment_id: int = Field(..., ge=1)
    risk_prediction_id: int | None = Field(default=None, ge=1)
    severity: AlertSeverity
    title: str = Field(..., min_length=2, max_length=150)
    message: str = Field(..., min_length=2)
    status: AlertStatus = "active"
    is_synthetic: bool = True
    data_source: str = Field(default="synthetic_dev_seed", max_length=64)


class AlertCreate(AlertBase):
    """Payload for creating an alert."""


class AlertRead(AlertBase):
    """Serialized alert returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime
