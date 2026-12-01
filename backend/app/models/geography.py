"""SQLAlchemy ORM model for flexible global geographic hierarchy."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class GeographicRegion(Base):
    """Flexible multi-level geographic node (world -> continent -> country -> admin_region -> district -> park -> corridor).

    Countries without states or districts simply attach lower nodes directly under the country node.
    """

    __tablename__ = "geographic_regions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    level: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    continent_code: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    iso_alpha2: Mapped[str | None] = mapped_column(String(4), nullable=True, index=True)
    iso_alpha3: Mapped[str | None] = mapped_column(String(4), nullable=True, index=True)
    admin_region_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    parent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("geographic_regions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    center_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    center_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    bbox_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_name: Mapped[str] = mapped_column(
        String(160), nullable=False, default="WILDLINK Reference Hierarchy"
    )
    source_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    source_license: Mapped[str] = mapped_column(
        String(120), nullable=False, default="Public Domain"
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    parent: Mapped["GeographicRegion | None"] = relationship(
        "GeographicRegion", remote_side=[id], backref="children"
    )
