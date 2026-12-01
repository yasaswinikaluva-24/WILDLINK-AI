"""API routes for monitored wildlife road segments."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.road_segment import RoadSegment
from app.schemas.road_segment import RoadSegmentRead
from app.services.geography_service import apply_global_filters_to_records

router = APIRouter(prefix="/road-segments", tags=["Road Segments"])


@router.get("", response_model=list[RoadSegmentRead])
def list_road_segments(
    baseline_risk_level: str | None = Query(
        default=None, description="Filter by baseline risk level (low, medium, high, critical)"
    ),
    corridor_name: str | None = Query(
        default=None, description="Filter by wildlife corridor name (substring match)"
    ),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    district_name: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    bbox: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> list[RoadSegment]:
    """Return monitored road segments and corridor polyline geometry with optional global filtering."""
    stmt = select(RoadSegment).order_by(RoadSegment.id)
    if baseline_risk_level is not None:
        stmt = stmt.where(RoadSegment.baseline_risk_level == baseline_risk_level)
    segments = list(db.scalars(stmt).all())
    return apply_global_filters_to_records(
        segments,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        corridor_name=corridor_name,
        bbox=bbox,
    )
