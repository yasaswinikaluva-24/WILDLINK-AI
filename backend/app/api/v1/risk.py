"""API routes for wildlife-road collision risk estimation."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.risk_prediction import (
    RiskCategory,
    RiskPredictRequest,
    RiskPredictResponse,
    RoadSegmentRiskRead,
)
from app.services.risk_service import list_road_segment_risks, predict_segment_risk

router = APIRouter(prefix="/risk", tags=["Risk Estimation"])


@router.post("/predict", response_model=RiskPredictResponse)
def predict_risk(
    payload: RiskPredictRequest,
    db: Session = Depends(get_db),
) -> RiskPredictResponse:
    """Estimate road-segment collision risk and persist the prediction in SQLite."""
    return predict_segment_risk(db=db, payload=payload)


@router.get("/road-segments", response_model=list[RoadSegmentRiskRead])
def get_road_segment_risks(
    risk_category: RiskCategory | None = Query(
        default=None,
        description="Filter by risk category (Low, Moderate, High, Critical)",
    ),
    refresh: bool = Query(
        default=False,
        description="Recompute live baseline estimates instead of reading stored predictions",
    ),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    district_name: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    corridor_name: str | None = Query(default=None, max_length=150),
    bbox: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> list[RoadSegmentRiskRead]:
    """Return collision risk scores and metadata for monitored road segments globally or filtered."""
    return list_road_segment_risks(
        db=db,
        risk_category=risk_category,
        refresh=refresh,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        corridor_name=corridor_name,
        bbox=bbox,
    )
