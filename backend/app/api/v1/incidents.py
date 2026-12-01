"""API routes for manual wildlife incident reporting, filtering, editing, and review."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.incident import (
    IncidentCreate,
    IncidentCreateResponse,
    IncidentListResponse,
    IncidentRead,
    IncidentReviewRequest,
    IncidentReviewResponse,
    IncidentStatus,
    IncidentType,
    IncidentUpdate,
)
from app.services.incident_service import (
    create_incident,
    get_incident_by_id,
    list_incidents,
    review_incident,
    update_incident,
)

router = APIRouter(prefix="/incidents", tags=["Wildlife Incidents"])


@router.post("", response_model=IncidentCreateResponse, status_code=status.HTTP_201_CREATED)
def submit_incident_report(
    payload: IncidentCreate,
    db: Session = Depends(get_db),
) -> IncidentCreateResponse:
    """Submit a manual wildlife incident report (starts unverified as 'submitted')."""
    return create_incident(db, payload)


@router.get("", response_model=IncidentListResponse)
def get_incidents(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status_filter: IncidentStatus | None = Query(default=None, alias="status"),
    incident_type: IncidentType | None = Query(default=None),
    road_segment_id: int | None = Query(default=None, ge=1),
    species: str | None = Query(default=None, max_length=64),
    flagged_duplicate: bool | None = Query(default=None),
    include_synthetic: bool = Query(default=True),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    district_name: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    bbox: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> IncidentListResponse:
    """Retrieve and filter manual wildlife incident reports with global geographic pagination."""
    return list_incidents(
        db,
        limit=limit,
        offset=offset,
        status_filter=status_filter,
        incident_type=incident_type,
        road_segment_id=road_segment_id,
        species=species,
        flagged_duplicate=flagged_duplicate,
        include_synthetic=include_synthetic,
        date_from=date_from,
        date_to=date_to,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        bbox=bbox,
    )


@router.get("/{incident_id}", response_model=IncidentRead)
def get_incident_detail(
    incident_id: int,
    db: Session = Depends(get_db),
) -> IncidentRead:
    """Retrieve a single wildlife incident report by ID."""
    return IncidentRead.model_validate(get_incident_by_id(db, incident_id))


@router.patch("/{incident_id}", response_model=IncidentRead)
def patch_incident(
    incident_id: int,
    payload: IncidentUpdate,
    db: Session = Depends(get_db),
) -> IncidentRead:
    """Update editable fields on a submitted or under-review wildlife incident."""
    return IncidentRead.model_validate(update_incident(db, incident_id, payload))


@router.post("/{incident_id}/review", response_model=IncidentReviewResponse)
def review_incident_status(
    incident_id: int,
    payload: IncidentReviewRequest,
    db: Session = Depends(get_db),
) -> IncidentReviewResponse:
    """Review an incident report and optionally integrate verified data into risk scoring."""
    return review_incident(db, incident_id, payload)
