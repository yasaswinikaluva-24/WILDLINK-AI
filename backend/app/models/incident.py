"""SQLAlchemy ORM model for manual wildlife incidents and review workflow."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.road_segment import RoadSegment


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WildlifeIncident(Base):
    """Stores manual wildlife incident reports, review status, and duplicate flags."""

    __tablename__ = "wildlife_incidents"
    __table_args__ = (
        Index("ix_wildlife_incidents_lat_lng", "latitude", "longitude"),
        Index("ix_wildlife_incidents_status_incident_at", "status", "incident_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    road_segment_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("road_segments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    incident_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="submitted", index=True
    )
    species: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown", index=True)
    animal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    incident_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_references_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    reporter_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reporter_role: Mapped[str] = mapped_column(
        String(32), nullable=False, default="community"
    )
    is_flagged_duplicate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    possible_duplicate_of_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("wildlife_incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    duplicate_flag_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    counted_in_history: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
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
    provenance_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    data_license: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    data_source: Mapped[str] = mapped_column(
        String(64), nullable=False, default="manual_incident_report"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    road_segment: Mapped["RoadSegment | None"] = relationship(
        "RoadSegment", back_populates="incidents"
    )
    possible_duplicate_of: Mapped["WildlifeIncident | None"] = relationship(
        "WildlifeIncident", remote_side="WildlifeIncident.id"
    )
