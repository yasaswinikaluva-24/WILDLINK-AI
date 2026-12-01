"""SQLAlchemy ORM model for evidence-based collision prevention recommendations."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.road_segment import RoadSegment


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PreventionRecommendation(Base):
    """Stores rule-based, decision-support wildlife collision prevention recommendations."""

    __tablename__ = "prevention_recommendations"
    __table_args__ = (
        Index(
            "ix_prevention_segment_intervention",
            "road_segment_id",
            "intervention_code",
        ),
        Index("ix_prevention_status_priority", "status", "priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    road_segment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    intervention_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    suggested_next_action: Mapped[str] = mapped_column(Text, nullable=False)
    limitations_json: Mapped[str] = mapped_column(Text, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    evidence_tier: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    is_synthetic_basis: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, index=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="proposed", index=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    analysis_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    road_segment: Mapped["RoadSegment"] = relationship(
        "RoadSegment", back_populates="prevention_recommendations"
    )
