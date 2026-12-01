"""API routes for Prevention Intelligence and intervention recommendations."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.prevention import (
    EvidenceTier,
    PreventionAnalyzeResponse,
    PreventionListResponse,
    PreventionRecommendationRead,
    PreventionStatusUpdateRequest,
    PreventionSummaryResponse,
    PriorityLevel,
    RecommendationStatus,
)
from app.services.prevention_service import (
    analyze_road_segment_prevention,
    get_prevention_recommendation_by_id,
    get_prevention_summary,
    list_prevention_recommendations,
    update_prevention_recommendation_status,
)

router = APIRouter(prefix="/prevention", tags=["Prevention Intelligence"])


@router.get("/recommendations", response_model=PreventionListResponse)
def get_recommendations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    road_segment_id: int | None = Query(default=None, ge=1),
    priority: PriorityLevel | None = Query(default=None),
    category: str | None = Query(default=None, max_length=64),
    status_filter: RecommendationStatus | None = Query(default=None, alias="status"),
    evidence_tier: EvidenceTier | None = Query(default=None),
    include_synthetic_only: bool = Query(default=True),
    search: str | None = Query(default=None, max_length=100),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    db: Session = Depends(get_db),
) -> PreventionListResponse:
    """List persisted collision prevention recommendations with filtering and pagination."""
    return list_prevention_recommendations(
        db,
        limit=limit,
        offset=offset,
        road_segment_id=road_segment_id,
        priority=priority,
        category=category,
        status_filter=status_filter,
        evidence_tier=evidence_tier,
        include_synthetic_only=include_synthetic_only,
        search=search,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        park_name=park_name,
    )


@router.get("/recommendations/{recommendation_id}", response_model=PreventionRecommendationRead)
def get_recommendation_detail(
    recommendation_id: int,
    db: Session = Depends(get_db),
) -> PreventionRecommendationRead:
    """Retrieve a single prevention recommendation with evidence and limitations."""
    return get_prevention_recommendation_by_id(db, recommendation_id)


@router.post("/analyze/{road_segment_id}", response_model=PreventionAnalyzeResponse)
def analyze_road_segment(
    road_segment_id: int,
    db: Session = Depends(get_db),
) -> PreventionAnalyzeResponse:
    """Analyze corridor evidence and persist/update prevention recommendations safely."""
    return analyze_road_segment_prevention(db, road_segment_id)


@router.patch(
    "/recommendations/{recommendation_id}/status",
    response_model=PreventionRecommendationRead,
)
def patch_recommendation_status(
    recommendation_id: int,
    payload: PreventionStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> PreventionRecommendationRead:
    """Update human-review status of a prevention recommendation."""
    return update_prevention_recommendation_status(db, recommendation_id, payload)


@router.get("/summary", response_model=PreventionSummaryResponse)
def prevention_summary(
    include_synthetic_only: bool = Query(default=True),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
) -> PreventionSummaryResponse:
    """Return aggregated prevention recommendation counts across priority, status, and evidence tiers."""
    return get_prevention_summary(
        db,
        include_synthetic_only=include_synthetic_only,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
    )
