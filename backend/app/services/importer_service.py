"""Lawful external dataset registry and dry-run/structured import architecture."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.data_source import DatasetImportRecord, DatasetSourceRegistry
from app.models.incident import WildlifeIncident
from app.schemas.incident import IncidentCreate
from app.services.geography_service import (
    BOUNDARY_SOURCE_LICENSE,
    BOUNDARY_SOURCE_NAME,
    BOUNDARY_SOURCE_URL,
    load_natural_earth_countries,
    resolve_continent_for_country,
    resolve_country_filter,
)
from app.services.incident_service import detect_possible_duplicate


class BaseDatasetConnector(ABC):
    """Abstract connector contract enforcing license, provenance, and non-fabrication checks."""

    source_key: str

    @abstractmethod
    def validate_record(self, raw_record: dict[str, Any]) -> tuple[bool, str | None]:
        """Validate a single record before dry-run acceptance or DB persistence."""


class StructuredIncidentConnector(BaseDatasetConnector):
    """Validates external/verified or community incident records using IncidentCreate constraints."""

    source_key = "structured_incident_import"

    def validate_record(self, raw_record: dict[str, Any]) -> tuple[bool, str | None]:
        try:
            IncidentCreate.model_validate(raw_record)
            return True, None
        except Exception as exc:
            return False, str(exc)


DEFAULT_DATASET_REGISTRY_SPECS: list[dict[str, Any]] = [
    {
        "source_key": "natural_earth_admin0",
        "source_name": BOUNDARY_SOURCE_NAME,
        "category": "boundaries",
        "source_url": BOUNDARY_SOURCE_URL,
        "license_name": BOUNDARY_SOURCE_LICENSE,
        "coverage_scope": "Global (1:110m simplified country boundaries & ISO 3166-1 codes)",
        "verification_policy": "spatial_reference_only",
        "provenance_notes": "Bundled static GeoJSON file from Natural Earth vector repository.",
        "limitations": "Generalized 1:110m coastline/admin boundaries; coarse overview only, not cadastral.",
        "connector_status": "active_bundled",
    },
    {
        "source_key": "osm_overpass_roads",
        "source_name": "OpenStreetMap Road Network (Overpass API Interface)",
        "category": "road_networks",
        "source_url": "https://overpass-api.de/",
        "license_name": "Open Database License (ODbL 1.0) — Attribution Required",
        "coverage_scope": "Global highway/road geometries (on-demand country/bbox connector)",
        "verification_policy": "requires_odbl_attribution_and_rate_limit_compliance",
        "provenance_notes": "Interface registered for lawful road-segment import per country bounding box.",
        "limitations": "Live Overpass API polling is disabled by default; requires explicit operator configuration and ODbL attribution.",
        "connector_status": "not_configured_interface_only",
    },
    {
        "source_key": "wdpa_protected_areas",
        "source_name": "World Database on Protected Areas (WDPA / Protected Planet)",
        "category": "protected_areas",
        "source_url": "https://www.protectedplanet.net/",
        "license_name": "Protected Planet / UNEP-WCMC Terms (Non-Commercial unless licensed)",
        "coverage_scope": "Global national parks, reserves, and biosphere polygons",
        "verification_policy": "requires_api_token_and_license_agreement",
        "provenance_notes": "Extensible boundary importer accepts authorized GeoJSON/API extracts into geographic_regions.",
        "limitations": "Not pre-configured with an API key; zero protected-area polygons are fabricated.",
        "connector_status": "not_configured_interface_only",
    },
    {
        "source_key": "gbif_wildlife_occurrences",
        "source_name": "GBIF / iNaturalist Biodiversity Occurrence Interface",
        "category": "species_occurrences",
        "source_url": "https://www.gbif.org/",
        "license_name": "CC0 1.0 / CC-BY 4.0 (per contributing dataset)",
        "coverage_scope": "Global geotagged species observations (presence-only)",
        "verification_policy": "presence_sighting_only_never_collision",
        "provenance_notes": "Occurrences map strictly to wildlife_sighting (never confirmed_collision) preserving dataset citation.",
        "limitations": "Presence observations carry observer sampling bias and are not road-mortality counts.",
        "connector_status": "not_configured_interface_only",
    },
    {
        "source_key": "official_transport_wildlife_portal",
        "source_name": "Government Transport / Wildlife Mortality Portal Connector",
        "category": "collision_incidents",
        "source_url": None,
        "license_name": "Public Sector Open Data / Explicit Agency License",
        "coverage_scope": "Configurable per country/province/highway authority",
        "verification_policy": "verified_if_official_provenance_and_license_confirmed",
        "provenance_notes": "Structured importer validates coordinates, ISO country codes, dates, and source provenance.",
        "limitations": "Only datasets accompanied by explicit license confirmation and source provenance may be ingested.",
        "connector_status": "configured_ready",
    },
    {
        "source_key": "community_unverified_reports",
        "source_name": "Manual & Citizen-Science Unverified Wildlife Reports",
        "category": "community_reports",
        "source_url": None,
        "license_name": "Contributor Submitted (Operator Review Required)",
        "coverage_scope": "Global citizen & field-station incident reporting",
        "verification_policy": "never_auto_verify_community",
        "provenance_notes": "All imported community reports remain status='submitted' until ranger/researcher review.",
        "limitations": "Subject to duplicate reporting and observer error prior to human review.",
        "connector_status": "configured_ready",
    },
]


def ensure_default_dataset_sources(db: Session) -> list[DatasetSourceRegistry]:
    """Idempotently register bundled and documented external dataset interfaces."""
    existing = {
        row.source_key: row for row in db.scalars(select(DatasetSourceRegistry)).all()
    }
    country_count = len(load_natural_earth_countries())

    changed = False
    for spec in DEFAULT_DATASET_REGISTRY_SPECS:
        row = existing.get(spec["source_key"])
        if row is None:
            row = DatasetSourceRegistry(
                source_key=spec["source_key"],
                source_name=spec["source_name"],
                category=spec["category"],
                source_url=spec["source_url"],
                license_name=spec["license_name"],
                coverage_scope=spec["coverage_scope"],
                verification_policy=spec["verification_policy"],
                provenance_notes=spec["provenance_notes"],
                limitations=spec["limitations"],
                connector_status=spec["connector_status"],
                last_retrieved_at=datetime.now(timezone.utc)
                if spec["source_key"] == "natural_earth_admin0"
                else None,
                record_count=country_count if spec["source_key"] == "natural_earth_admin0" else 0,
            )
            db.add(row)
            changed = True
        elif spec["source_key"] == "natural_earth_admin0" and row.record_count == 0 and country_count > 0:
            row.record_count = country_count
            row.last_retrieved_at = datetime.now(timezone.utc)
            changed = True

    if changed:
        db.commit()
    return list(db.scalars(select(DatasetSourceRegistry).order_by(DatasetSourceRegistry.id)).all())


def list_dataset_sources(db: Session) -> list[DatasetSourceRegistry]:
    """Return registered global dataset sources and their connector/license metadata."""
    return ensure_default_dataset_sources(db)


def import_structured_incidents(
    db: Session,
    *,
    source_key: str,
    source_url: str | None,
    license_name: str,
    license_confirmed: bool,
    dry_run: bool,
    verify_as_official: bool,
    imported_by: str,
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate and optionally ingest lawful external wildlife incident records preserving provenance.

    Community sources are NEVER auto-verified even if verify_as_official=True.
    """
    ensure_default_dataset_sources(db)
    if not license_confirmed and not dry_run:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Live dataset ingestion requires license_confirmed=True to respect external data licenses.",
        )

    connector = StructuredIncidentConnector()
    source_row = db.scalar(
        select(DatasetSourceRegistry).where(DatasetSourceRegistry.source_key == source_key)
    )
    allow_verified = (
        verify_as_official
        and source_key == "official_transport_wildlife_portal"
        and bool(source_url and source_url.strip())
    )
    verification_note = (
        "Records ingested from verified official transport/wildlife portal with provenance URL."
        if allow_verified
        else "Imported records enter status='submitted' and require human verification (community or unverified policy)."
    )

    rejection_reasons: list[str] = []
    accepted_payloads: list[IncidentCreate] = []
    for idx, raw in enumerate(records):
        enriched = dict(raw)
        enriched.setdefault("data_source", source_key[:64])
        if source_url and not enriched.get("provenance_url"):
            enriched["provenance_url"] = source_url
        if not enriched.get("data_license"):
            enriched["data_license"] = license_name
        enriched["is_synthetic"] = bool(enriched.get("is_synthetic", False))

        ok, err = connector.validate_record(enriched)
        if not ok:
            rejection_reasons.append(f"Record #{idx + 1}: {err}")
            continue
        accepted_payloads.append(IncidentCreate.model_validate(enriched))

    imported_count = 0
    if not dry_run and accepted_payloads:
        for payload in accepted_payloads:
            iso3 = resolve_country_filter(payload.country_code)
            continent = payload.continent_code or resolve_continent_for_country(iso3)
            dup_match, dup_reason = detect_possible_duplicate(
                db,
                latitude=payload.latitude,
                longitude=payload.longitude,
                incident_at=payload.incident_at,
                species=payload.species or "unknown",
            )
            inc_status = "verified" if (allow_verified and dup_match is None) else "submitted"
            incident = WildlifeIncident(
                road_segment_id=payload.road_segment_id,
                incident_type=payload.incident_type,
                status=inc_status,
                species=payload.species or "unknown",
                animal_count=payload.animal_count,
                incident_at=payload.incident_at,
                latitude=payload.latitude,
                longitude=payload.longitude,
                description=payload.description,
                evidence_references_json=json.dumps(payload.evidence_references),
                reporter_name=payload.reporter_name or imported_by,
                reporter_role=payload.reporter_role,
                is_flagged_duplicate=dup_match is not None,
                possible_duplicate_of_id=dup_match.id if dup_match else None,
                duplicate_flag_reason=dup_reason,
                reviewed_by=imported_by if inc_status == "verified" else None,
                reviewed_at=datetime.now(timezone.utc) if inc_status == "verified" else None,
                counted_in_history=inc_status == "verified",
                continent_code=continent,
                country_code=iso3,
                admin_region=payload.admin_region,
                district_name=payload.district_name,
                park_name=payload.park_name,
                provenance_url=payload.provenance_url or source_url,
                data_license=payload.data_license or license_name,
                is_synthetic=payload.is_synthetic,
                data_source=payload.data_source,
            )
            db.add(incident)
            db.flush()
            imported_count += 1

        if source_row is not None:
            source_row.record_count = (source_row.record_count or 0) + imported_count
            source_row.last_retrieved_at = datetime.now(timezone.utc)

        log = DatasetImportRecord(
            source_key=source_key,
            target_table="wildlife_incidents",
            status="completed",
            dry_run=False,
            license_confirmed=license_confirmed,
            records_processed=len(records),
            records_imported=imported_count,
            records_rejected=len(rejection_reasons),
            notes=verification_note,
            imported_by=imported_by,
        )
        db.add(log)
        db.commit()

    return {
        "source_key": source_key,
        "status": "dry_run_validated" if dry_run else "imported",
        "dry_run": dry_run,
        "records_processed": len(records),
        "records_imported": imported_count if not dry_run else len(accepted_payloads),
        "records_rejected": len(rejection_reasons),
        "rejection_reasons": rejection_reasons[:25],
        "verification_note": verification_note,
        "limitations": [
            "External dataset imports never fabricate missing species, coordinates, or timestamps.",
            "Community and unverified sources are never automatically promoted to status='verified'.",
        ],
    }
