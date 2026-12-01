"""SQLAlchemy ORM models for lawful external dataset registry and import logs."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DatasetSourceRegistry(Base):
    """Documents external or bundled spatial/wildlife data sources with license & provenance."""

    __tablename__ = "dataset_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    source_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    license_name: Mapped[str] = mapped_column(String(120), nullable=False)
    coverage_scope: Mapped[str] = mapped_column(String(200), nullable=False)
    verification_policy: Mapped[str] = mapped_column(String(120), nullable=False)
    provenance_notes: Mapped[str] = mapped_column(Text, nullable=False)
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    connector_status: Mapped[str] = mapped_column(
        String(48), nullable=False, default="not_configured_interface_only"
    )
    last_retrieved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )


class DatasetImportRecord(Base):
    """Audit trail of lawful dataset import executions or dry-run validations."""

    __tablename__ = "dataset_import_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_table: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    license_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    records_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    imported_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
