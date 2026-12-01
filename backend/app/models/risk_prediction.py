"""SQLAlchemy ORM model for wildlife-road collision risk predictions."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.alert import Alert
    from app.models.detection import Detection
    from app.models.road_segment import RoadSegment


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RiskPrediction(Base):
    """Stores collision risk scores and severity levels for road segments."""

    __tablename__ = "risk_predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    road_segment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    detection_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("detections.id", ondelete="SET NULL"), nullable=True, index=True
    )
    risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    weather_condition: Mapped[str | None] = mapped_column(String(32), nullable=True)
    time_of_day: Mapped[str | None] = mapped_column(String(32), nullable=True)
    visibility_meters: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False, default="unassigned")
    contributing_factors_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_source: Mapped[str] = mapped_column(
        String(64), nullable=False, default="synthetic_dev_seed"
    )
    predicted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )

    road_segment: Mapped["RoadSegment"] = relationship(
        "RoadSegment", back_populates="risk_predictions"
    )
    detection: Mapped["Detection | None"] = relationship(
        "Detection", back_populates="risk_predictions"
    )
    alerts: Mapped[list["Alert"]] = relationship("Alert", back_populates="risk_prediction")
