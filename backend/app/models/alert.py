"""SQLAlchemy ORM model for collision prevention alerts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.risk_prediction import RiskPrediction
    from app.models.road_segment import RoadSegment


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Alert(Base):
    """Represents a wildlife-road collision warning or ranger alert."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    road_segment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    risk_prediction_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("risk_predictions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    severity: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", index=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_source: Mapped[str] = mapped_column(
        String(64), nullable=False, default="synthetic_dev_seed"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, index=True
    )

    road_segment: Mapped["RoadSegment"] = relationship("RoadSegment", back_populates="alerts")
    risk_prediction: Mapped["RiskPrediction | None"] = relationship(
        "RiskPrediction", back_populates="alerts"
    )
