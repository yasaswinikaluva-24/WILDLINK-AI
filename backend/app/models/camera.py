"""SQLAlchemy ORM model for roadside monitoring camera stations (image-upload based)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.detection import Detection
    from app.models.road_segment import RoadSegment


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Camera(Base):
    """Represents a roadside monitoring station used for image uploads and reporting."""

    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    road_segment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    capture_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="image_upload"
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    continent_code: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    admin_region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    park_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_source: Mapped[str] = mapped_column(
        String(64), nullable=False, default="synthetic_dev_seed"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    road_segment: Mapped["RoadSegment"] = relationship("RoadSegment", back_populates="cameras")
    detections: Mapped[list["Detection"]] = relationship("Detection", back_populates="camera")
