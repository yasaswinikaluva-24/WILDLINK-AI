"""SQLAlchemy ORM model for wildlife detections and manual incident reports."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.camera import Camera
    from app.models.risk_prediction import RiskPrediction
    from app.models.road_segment import RoadSegment


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Detection(Base):
    """Stores wildlife detections from uploaded images, manual incident reports, or historical records."""

    __tablename__ = "detections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="image_upload", index=True
    )
    camera_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True, index=True
    )
    road_segment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    species: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    animal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    bbox_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reported_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )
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

    camera: Mapped["Camera | None"] = relationship("Camera", back_populates="detections")
    road_segment: Mapped["RoadSegment"] = relationship("RoadSegment", back_populates="detections")
    risk_predictions: Mapped[list["RiskPrediction"]] = relationship(
        "RiskPrediction", back_populates="detection"
    )
