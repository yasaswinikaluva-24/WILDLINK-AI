"""SQLAlchemy ORM model for monitored wildlife road segments/corridors."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.alert import Alert
    from app.models.camera import Camera
    from app.models.detection import Detection
    from app.models.geography import GeographicRegion
    from app.models.incident import WildlifeIncident
    from app.models.prevention import PreventionRecommendation
    from app.models.risk_prediction import RiskPrediction


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RoadSegment(Base):
    """Represents a monitored highway/road segment crossing a wildlife corridor."""

    __tablename__ = "road_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    corridor_name: Mapped[str] = mapped_column(String(150), nullable=False)
    start_lat: Mapped[float] = mapped_column(Float, nullable=False)
    start_lng: Mapped[float] = mapped_column(Float, nullable=False)
    end_lat: Mapped[float] = mapped_column(Float, nullable=False)
    end_lng: Mapped[float] = mapped_column(Float, nullable=False)
    geometry_json: Mapped[str] = mapped_column(Text, nullable=False)
    speed_limit_kmh: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    habitat_type: Mapped[str] = mapped_column(String(64), nullable=False, default="forest_corridor")
    baseline_risk_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default="low", index=True
    )
    historical_incident_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    continent_code: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    admin_region: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    district_name: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    park_name: Mapped[str | None] = mapped_column(String(150), nullable=True, index=True)
    geographic_region_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("geographic_regions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_source: Mapped[str] = mapped_column(
        String(64), nullable=False, default="synthetic_dev_seed"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    cameras: Mapped[list["Camera"]] = relationship(
        "Camera", back_populates="road_segment", cascade="all, delete-orphan"
    )
    detections: Mapped[list["Detection"]] = relationship(
        "Detection", back_populates="road_segment", cascade="all, delete-orphan"
    )
    risk_predictions: Mapped[list["RiskPrediction"]] = relationship(
        "RiskPrediction", back_populates="road_segment", cascade="all, delete-orphan"
    )
    alerts: Mapped[list["Alert"]] = relationship(
        "Alert", back_populates="road_segment", cascade="all, delete-orphan"
    )
    incidents: Mapped[list["WildlifeIncident"]] = relationship(
        "WildlifeIncident", back_populates="road_segment"
    )
    prevention_recommendations: Mapped[list["PreventionRecommendation"]] = relationship(
        "PreventionRecommendation",
        back_populates="road_segment",
        cascade="all, delete-orphan",
    )
