"""Service layer for manual wildlife incident reporting, review, and duplicate detection."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.ai.feature_builder import haversine_km
from app.config import settings
from app.models.incident import WildlifeIncident
from app.models.road_segment import RoadSegment
from app.schemas.incident import (
    IncidentCreate,
    IncidentCreateResponse,
    IncidentListResponse,
    IncidentRead,
    IncidentReviewRequest,
    IncidentReviewResponse,
    IncidentUpdate,
)
from app.schemas.risk_prediction import RiskPredictRequest, RiskPredictResponse
from app.services.geography_service import (
    resolve_continent_for_country,
    resolve_country_filter,
)
from app.services.risk_service import predict_segment_risk

ALLOWED_REVIEW_TRANSITIONS: dict[str, set[str]] = {
    "submitted": {"under_review", "verified", "rejected"},
    "under_review": {"under_review", "verified", "rejected"},
    "verified": {"under_review", "verified", "rejected"},
    "rejected": {"under_review"},
}


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive SQLite datetimes to timezone-aware UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _validate_road_segment(db: Session, road_segment_id: int | None) -> RoadSegment | None:
    if road_segment_id is None:
        return None
    segment = db.get(RoadSegment, road_segment_id)
    if segment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Road segment with id={road_segment_id} was not found.",
        )
    return segment


def detect_possible_duplicate(
    db: Session,
    *,
    latitude: float,
    longitude: float,
    incident_at: datetime,
    species: str,
    exclude_incident_id: int | None = None,
    distance_threshold_meters: float | None = None,
    time_window_minutes: int | None = None,
) -> tuple[WildlifeIncident | None, str | None]:
    """Check non-rejected incidents within spatial and temporal thresholds for possible duplicates."""
    max_dist_m = (
        distance_threshold_meters
        if distance_threshold_meters is not None
        else settings.incident_duplicate_distance_meters
    )
    window_min = (
        time_window_minutes
        if time_window_minutes is not None
        else settings.incident_duplicate_time_window_minutes
    )

    target_dt = ensure_utc(incident_at)
    window_start = target_dt - timedelta(minutes=window_min)
    window_end = target_dt + timedelta(minutes=window_min)

    stmt = select(WildlifeIncident).where(
        WildlifeIncident.status != "rejected",
        WildlifeIncident.incident_at >= window_start,
        WildlifeIncident.incident_at <= window_end,
    )
    if exclude_incident_id is not None:
        stmt = stmt.where(WildlifeIncident.id != exclude_incident_id)

    candidates = list(db.scalars(stmt.order_by(WildlifeIncident.incident_at)).all())
    best_match: WildlifeIncident | None = None
    best_distance_m = float("inf")
    best_minutes_diff = 0.0

    for candidate in candidates:
        species_compatible = (
            species == candidate.species
            or species == "unknown"
            or candidate.species == "unknown"
        )
        if not species_compatible:
            continue

        dist_m = haversine_km(latitude, longitude, candidate.latitude, candidate.longitude) * 1000.0
        if dist_m <= max_dist_m and dist_m < best_distance_m:
            best_match = candidate
            best_distance_m = dist_m
            best_minutes_diff = (
                abs((target_dt - ensure_utc(candidate.incident_at)).total_seconds()) / 60.0
            )

    if best_match is None:
        return None, None

    reason = (
        f"Possible duplicate of incident #{best_match.id} ({best_match.species}, "
        f"{best_match.incident_type}): {best_distance_m:.0f}m apart and "
        f"{best_minutes_diff:.0f} min difference (thresholds: {max_dist_m:.0f}m / {window_min} min)."
    )
    return best_match, reason


def create_incident(db: Session, payload: IncidentCreate) -> IncidentCreateResponse:
    """Create a manual wildlife incident report, always starting as 'submitted'."""
    segment = _validate_road_segment(db, payload.road_segment_id)

    duplicate_match, duplicate_reason = detect_possible_duplicate(
        db,
        latitude=payload.latitude,
        longitude=payload.longitude,
        incident_at=payload.incident_at,
        species=payload.species or "unknown",
    )

    resolved_country = resolve_country_filter(payload.country_code) or (
        segment.country_code if segment else None
    )
    resolved_continent = (
        (payload.continent_code.strip().upper() if payload.continent_code else None)
        or resolve_continent_for_country(resolved_country)
        or (segment.continent_code if segment else None)
    )

    # Community and manual submissions always begin unverified ('submitted')
    incident = WildlifeIncident(
        road_segment_id=payload.road_segment_id,
        incident_type=payload.incident_type,
        status="submitted",
        species=payload.species or "unknown",
        animal_count=payload.animal_count,
        incident_at=ensure_utc(payload.incident_at),
        latitude=payload.latitude,
        longitude=payload.longitude,
        description=payload.description,
        evidence_references_json=json.dumps(payload.evidence_references),
        reporter_name=payload.reporter_name,
        reporter_role=payload.reporter_role,
        is_flagged_duplicate=duplicate_match is not None,
        possible_duplicate_of_id=duplicate_match.id if duplicate_match else None,
        duplicate_flag_reason=duplicate_reason,
        continent_code=resolved_continent,
        country_code=resolved_country,
        admin_region=payload.admin_region or (segment.admin_region if segment else None),
        district_name=payload.district_name or (segment.district_name if segment else None),
        park_name=payload.park_name or (segment.park_name if segment else None),
        geographic_region_id=payload.geographic_region_id
        or (segment.geographic_region_id if segment else None),
        provenance_url=payload.provenance_url,
        data_license=payload.data_license,
        is_synthetic=payload.is_synthetic,
        data_source=payload.data_source,
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)

    message = "Wildlife incident report submitted with status 'submitted' awaiting review."
    if duplicate_reason:
        message += " Flagged as a possible duplicate for human review (not automatically deleted)."

    return IncidentCreateResponse(
        incident=IncidentRead.model_validate(incident),
        duplicate_warning=duplicate_reason,
        message=message,
    )


def get_incident_by_id(db: Session, incident_id: int) -> WildlifeIncident:
    incident = db.get(WildlifeIncident, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Wildlife incident with id={incident_id} was not found.",
        )
    return incident


def list_incidents(
    db: Session,
    *,
    limit: int = 50,
    offset: int = 0,
    status_filter: str | None = None,
    incident_type: str | None = None,
    road_segment_id: int | None = None,
    species: str | None = None,
    flagged_duplicate: bool | None = None,
    include_synthetic: bool = True,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    district_name: str | None = None,
    park_name: str | None = None,
    bbox: str | None = None,
) -> IncidentListResponse:
    """List and filter wildlife incident reports with global geographic and temporal pagination."""
    conditions = []
    if status_filter is not None:
        conditions.append(WildlifeIncident.status == status_filter)
    if incident_type is not None:
        conditions.append(WildlifeIncident.incident_type == incident_type)
    if road_segment_id is not None:
        conditions.append(WildlifeIncident.road_segment_id == road_segment_id)
    if species is not None:
        conditions.append(WildlifeIncident.species.ilike(species.strip().replace(" ", "_")))
    if flagged_duplicate is not None:
        conditions.append(WildlifeIncident.is_flagged_duplicate.is_(flagged_duplicate))
    if not include_synthetic:
        conditions.append(WildlifeIncident.is_synthetic.is_(False))
    if date_from is not None:
        conditions.append(WildlifeIncident.incident_at >= ensure_utc(date_from))
    if date_to is not None:
        conditions.append(WildlifeIncident.incident_at <= ensure_utc(date_to))
    if continent_code:
        conditions.append(WildlifeIncident.continent_code == continent_code.strip().upper())
    if country_code:
        resolved = resolve_country_filter(country_code)
        conditions.append(WildlifeIncident.country_code == resolved)
    if admin_region and admin_region.strip():
        conditions.append(WildlifeIncident.admin_region.ilike(f"%{admin_region.strip()}%"))
    if district_name and district_name.strip():
        conditions.append(WildlifeIncident.district_name.ilike(f"%{district_name.strip()}%"))
    if park_name and park_name.strip():
        conditions.append(WildlifeIncident.park_name.ilike(f"%{park_name.strip()}%"))
    if bbox and bbox.strip():
        parts = [p.strip() for p in bbox.split(",")]
        if len(parts) != 4:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="bbox must contain 4 comma-separated numbers: min_lng,min_lat,max_lng,max_lat",
            )
        try:
            min_lng, min_lat, max_lng, max_lat = (float(x) for x in parts)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="bbox coordinates must be numeric floats.",
            ) from exc
        conditions.append(WildlifeIncident.latitude >= min_lat)
        conditions.append(WildlifeIncident.latitude <= max_lat)
        conditions.append(WildlifeIncident.longitude >= min_lng)
        conditions.append(WildlifeIncident.longitude <= max_lng)

    count_stmt = select(func.count(WildlifeIncident.id))
    query_stmt = select(WildlifeIncident)
    for cond in conditions:
        count_stmt = count_stmt.where(cond)
        query_stmt = query_stmt.where(cond)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            query_stmt.order_by(desc(WildlifeIncident.incident_at), desc(WildlifeIncident.id))
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return IncidentListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[IncidentRead.model_validate(row) for row in rows],
    )


def update_incident(
    db: Session,
    incident_id: int,
    payload: IncidentUpdate,
) -> WildlifeIncident:
    """Update editable fields on an incident (re-evaluates duplicate flag if location/time changed)."""
    incident = get_incident_by_id(db, incident_id)
    if incident.status == "rejected":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Rejected incidents cannot be edited directly; transition back to 'under_review' first.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "road_segment_id" in updates:
        _validate_road_segment(db, updates["road_segment_id"])

    if "evidence_references" in updates:
        evidence = updates.pop("evidence_references") or []
        incident.evidence_references_json = json.dumps(evidence)

    for key, value in updates.items():
        if key == "incident_at":
            if value is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="incident_at cannot be null.",
                )
            setattr(incident, key, ensure_utc(value))
        elif key in {"latitude", "longitude", "animal_count", "incident_type"} and value is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{key} cannot be null.",
            )
        elif value is not None or key in {
            "description",
            "road_segment_id",
            "admin_region",
            "district_name",
            "park_name",
            "provenance_url",
            "data_license",
        }:
            if key == "country_code" and value is not None:
                norm_c = resolve_country_filter(value)
                incident.country_code = norm_c
                if "continent_code" not in updates and norm_c:
                    incident.continent_code = resolve_continent_for_country(norm_c)
            elif key == "continent_code" and value is not None:
                incident.continent_code = value.strip().upper()
            else:
                setattr(incident, key, value)

    if any(k in updates for k in ("latitude", "longitude", "incident_at", "species")):
        dup_match, dup_reason = detect_possible_duplicate(
            db,
            latitude=incident.latitude,
            longitude=incident.longitude,
            incident_at=incident.incident_at,
            species=incident.species,
            exclude_incident_id=incident.id,
        )
        incident.is_flagged_duplicate = dup_match is not None
        incident.possible_duplicate_of_id = dup_match.id if dup_match else None
        incident.duplicate_flag_reason = dup_reason

    db.commit()
    db.refresh(incident)
    return incident


def review_incident(
    db: Session,
    incident_id: int,
    payload: IncidentReviewRequest,
) -> IncidentReviewResponse:
    """Transition incident verification status and integrate verified incidents with risk engine."""
    incident = get_incident_by_id(db, incident_id)
    allowed_next = ALLOWED_REVIEW_TRANSITIONS.get(incident.status, set())
    if payload.status not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid status transition from '{incident.status}' to '{payload.status}'. "
                f"Allowed transitions: {sorted(allowed_next)}."
            ),
        )

    incident.status = payload.status
    incident.reviewed_by = payload.reviewed_by.strip()
    incident.review_notes = payload.review_notes
    incident.reviewed_at = datetime.now(timezone.utc)

    if payload.clear_duplicate_flag:
        incident.is_flagged_duplicate = False
        incident.duplicate_flag_reason = None

    risk_update: RiskPredictResponse | None = None
    risk_note = "No risk update triggered because incident is not verified."

    if payload.status == "verified":
        if incident.road_segment_id is None:
            risk_note = (
                "Incident verified, but road_segment_id is not assigned; "
                "risk calculation was not updated due to insufficient corridor mapping."
            )
        else:
            segment = db.get(RoadSegment, incident.road_segment_id)
            if segment is None:
                risk_note = "Linked road segment no longer exists; risk calculation skipped."
            else:
                if (
                    incident.incident_type == "confirmed_collision"
                    and not incident.counted_in_history
                    and not incident.is_synthetic
                ):
                    segment.historical_incident_count += 1
                    incident.counted_in_history = True

                species_arg = None if incident.species == "unknown" else incident.species
                risk_update = predict_segment_risk(
                    db,
                    RiskPredictRequest(
                        road_segment_id=segment.id,
                        species=species_arg,
                        animal_count=incident.animal_count,
                        observed_at=ensure_utc(incident.incident_at),
                        persist=True,
                    ),
                    commit=False,
                )
                synthetic_note = (
                    " (synthetic-labelled incident)" if incident.is_synthetic else " (real incident report)"
                )
                risk_note = (
                    f"Verified {incident.incident_type}{synthetic_note} integrated into "
                    f"Module 2 risk estimation for {segment.code}."
                )

    db.commit()
    db.refresh(incident)

    return IncidentReviewResponse(
        incident=IncidentRead.model_validate(incident),
        risk_update=risk_update,
        risk_integration_note=risk_note,
    )
