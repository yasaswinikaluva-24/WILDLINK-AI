"""API routes for geospatial hotspot analysis, trends, and analytical summaries."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.incident import (
    AnalyticsSummaryResponse,
    GeospatialHotspotsResponse,
    IncidentTrendsResponse,
)
from app.services.analytics_service import (
    get_analytics_summary,
    get_geospatial_hotspots,
    get_incident_trends,
)

router = APIRouter(prefix="/analytics", tags=["Geospatial Analytics"])


@router.get("/summary", response_model=AnalyticsSummaryResponse)
def analytics_summary(
    include_synthetic: bool = Query(default=True),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    district_name: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    species: str | None = Query(default=None, max_length=64),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    bbox: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> AnalyticsSummaryResponse:
    """Return dashboard-ready incident, species, hotspot, and trend summaries globally or filtered."""
    return get_analytics_summary(
        db,
        include_synthetic=include_synthetic,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        species=species,
        date_from=date_from,
        date_to=date_to,
        bbox=bbox,
    )


@router.get("/hotspots", response_model=GeospatialHotspotsResponse)
def geospatial_hotspots(
    include_unverified: bool = Query(
        default=False,
        description="Include unverified/pending reports in spatial clusters (defaults to verified only)",
    ),
    include_synthetic: bool = Query(default=True),
    radius_meters: float | None = Query(default=None, ge=50.0, le=20000.0),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    district_name: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    species: str | None = Query(default=None, max_length=64),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    bbox: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> GeospatialHotspotsResponse:
    """Identify historical geospatial hotspot clusters and per-segment incident counts."""
    return get_geospatial_hotspots(
        db,
        include_unverified=include_unverified,
        include_synthetic=include_synthetic,
        radius_meters=radius_meters,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        species=species,
        date_from=date_from,
        date_to=date_to,
        bbox=bbox,
    )


@router.get("/trends", response_model=IncidentTrendsResponse)
def incident_trends(
    granularity: Literal["day", "week", "month"] = Query(default="day"),
    include_unverified: bool = Query(default=False),
    include_synthetic: bool = Query(default=True),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    district_name: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    species: str | None = Query(default=None, max_length=64),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    bbox: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> IncidentTrendsResponse:
    """Return temporal incident trends, time-of-day windows, and species distribution."""
    return get_incident_trends(
        db,
        granularity=granularity,
        include_unverified=include_unverified,
        include_synthetic=include_synthetic,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        species=species,
        date_from=date_from,
        date_to=date_to,
        bbox=bbox,
    )
