"""Pydantic schemas for roadside monitoring camera stations."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CameraCaptureMode = Literal["image_upload", "manual_station"]
CameraStatus = Literal["active", "maintenance", "inactive"]


class CameraBase(BaseModel):
    """Shared attributes for monitoring stations."""

    camera_code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    road_segment_id: int = Field(..., ge=1)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    capture_mode: CameraCaptureMode = "image_upload"
    status: CameraStatus = "active"
    notes: str | None = None
    continent_code: str | None = Field(default=None, max_length=8)
    country_code: str | None = Field(default=None, max_length=8)
    admin_region: str | None = Field(default=None, max_length=120)
    district_name: str | None = Field(default=None, max_length=120)
    park_name: str | None = Field(default=None, max_length=150)
    is_synthetic: bool = True
    data_source: str = Field(default="synthetic_dev_seed", max_length=64)


class CameraCreate(CameraBase):
    """Payload for registering a camera station."""


class CameraRead(CameraBase):
    """Serialized camera station returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
