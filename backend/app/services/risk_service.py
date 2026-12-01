"""Business logic orchestrating feature extraction, risk inference, and SQLite storage."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.ai.feature_builder import build_feature_record
from app.ai.risk_model import BASE_PREDICTION_LIMITATIONS, RiskModelService, risk_model_service
from app.config import settings
from app.models.detection import Detection
from app.models.risk_prediction import RiskPrediction
from app.models.road_segment import RoadSegment
from app.schemas.risk_prediction import (
    RiskPredictRequest,
    RiskPredictResponse,
    RoadSegmentRiskRead,
)

DB_LEVEL_TO_CATEGORY: dict[str, str] = {
    "low": "Low",
    "medium": "Moderate",
    "moderate": "Moderate",
    "high": "High",
    "critical": "Critical",
}


def ensure_risk_model_ready(model_service: RiskModelService = risk_model_service) -> None:
    """Guarantee the risk model is loaded cleanly even if lifespan was skipped."""
    if not model_service.is_loaded:
        model_service.load_or_train(
            dataset_path=settings.synthetic_risk_dataset_path,
            model_path=settings.risk_model_path,
            metadata_path=settings.risk_model_metadata_path,
            allowed_dir=settings.artifacts_dir,
            auto_train=settings.auto_train_risk_model_on_startup,
        )


def predict_segment_risk(
    db: Session,
    payload: RiskPredictRequest,
    model_service: RiskModelService = risk_model_service,
    *,
    commit: bool = True,
) -> RiskPredictResponse:
    """Validate segment/detection context, run risk inference, and store in SQLite."""
    ensure_risk_model_ready(model_service)

    segment = db.get(RoadSegment, payload.road_segment_id)
    if segment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Road segment with id={payload.road_segment_id} was not found.",
        )

    detection: Detection | None = None
    if payload.detection_id is not None:
        detection = db.get(Detection, payload.detection_id)
        if detection is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Detection with id={payload.detection_id} was not found.",
            )
        if detection.road_segment_id != segment.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Detection id={detection.id} belongs to road_segment_id={detection.road_segment_id}, "
                    f"not road_segment_id={segment.id}."
                ),
            )

    recent_detection_count = int(
        db.scalar(
            select(func.count(Detection.id)).where(Detection.road_segment_id == segment.id)
        )
        or 0
    )

    species = payload.species or (detection.species if detection else None)
    animal_count = (
        payload.animal_count
        if payload.animal_count is not None
        else (detection.animal_count if detection else None)
    )
    observed_at = payload.observed_at or (detection.observed_at if detection else None)

    built = build_feature_record(
        segment,
        recent_detection_count=recent_detection_count,
        weather_condition=payload.weather_condition,
        time_of_day=payload.time_of_day,
        visibility_meters=payload.visibility_meters,
        traffic_volume_level=payload.traffic_volume_level,
        species=species,
        animal_count=animal_count,
        observed_at=observed_at,
    )
    result = model_service.predict(built)
    predicted_at = datetime.now(timezone.utc)

    prediction_id: int | None = None
    if payload.persist:
        record = RiskPrediction(
            road_segment_id=segment.id,
            detection_id=detection.id if detection else None,
            risk_score=result.risk_score,
            risk_level=result.risk_level_db,
            weather_condition=str(built.features["weather_condition"]),
            time_of_day=str(built.features["time_of_day"]),
            visibility_meters=int(built.features["visibility_meters"]),
            model_version=result.model_version,
            contributing_factors_json=json.dumps(result.contributing_factors),
            is_synthetic=result.is_synthetic_model,
            data_source=result.data_source,
            predicted_at=predicted_at,
        )
        db.add(record)
        db.flush()
        if commit:
            db.commit()
            db.refresh(record)
        prediction_id = record.id

    return RiskPredictResponse(
        prediction_id=prediction_id,
        road_segment_id=segment.id,
        road_segment_code=segment.code,
        road_segment_name=segment.name,
        risk_score=result.risk_score,
        risk_category=result.risk_category,  # type: ignore[arg-type]
        contributing_factors=result.contributing_factors,
        model_version=result.model_version,
        data_source=result.data_source,
        is_synthetic_model=result.is_synthetic_model,
        prediction_limitations=result.prediction_limitations,
        missing_or_defaulted_inputs=result.missing_or_defaulted_inputs,
        predicted_at=predicted_at,
    )


def list_road_segment_risks(
    db: Session,
    *,
    risk_category: str | None = None,
    refresh: bool = False,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    district_name: str | None = None,
    park_name: str | None = None,
    corridor_name: str | None = None,
    bbox: str | None = None,
    model_service: RiskModelService = risk_model_service,
) -> list[RoadSegmentRiskRead]:
    """Return monitored road segments with stored or baseline risk estimates, optionally filtered globally."""
    from app.services.geography_service import apply_global_filters_to_records

    ensure_risk_model_ready(model_service)
    raw_segments = list(db.scalars(select(RoadSegment).order_by(RoadSegment.id)).all())
    segments = apply_global_filters_to_records(
        raw_segments,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        corridor_name=corridor_name,
        bbox=bbox,
    )

    items: list[RoadSegmentRiskRead] = []
    for segment in segments:
        geometry = json.loads(segment.geometry_json)
        latest_pred: RiskPrediction | None = None
        if not refresh:
            latest_pred = db.scalar(
                select(RiskPrediction)
                .where(RiskPrediction.road_segment_id == segment.id)
                .order_by(desc(RiskPrediction.predicted_at), desc(RiskPrediction.id))
                .limit(1)
            )

        if latest_pred is not None:
            factors = (
                json.loads(latest_pred.contributing_factors_json)
                if latest_pred.contributing_factors_json
                else []
            )
            category = DB_LEVEL_TO_CATEGORY.get(latest_pred.risk_level.lower(), "Moderate")
            limitations = list(BASE_PREDICTION_LIMITATIONS)
            if latest_pred.is_synthetic:
                limitations.append(
                    f"Stored prediction sourced from {latest_pred.data_source} ({latest_pred.model_version})."
                )
            entry = RoadSegmentRiskRead(
                road_segment_id=segment.id,
                code=segment.code,
                name=segment.name,
                corridor_name=segment.corridor_name,
                geometry=geometry,
                speed_limit_kmh=segment.speed_limit_kmh,
                habitat_type=segment.habitat_type,
                baseline_risk_level=segment.baseline_risk_level,
                historical_incident_count=segment.historical_incident_count,
                continent_code=segment.continent_code,
                country_code=segment.country_code,
                admin_region=segment.admin_region,
                district_name=segment.district_name,
                park_name=segment.park_name,
                prediction_id=latest_pred.id,
                risk_score=round(float(latest_pred.risk_score), 4),
                risk_category=category,  # type: ignore[arg-type]
                contributing_factors=factors if isinstance(factors, list) else [],
                model_version=latest_pred.model_version,
                data_source=latest_pred.data_source,
                is_synthetic_model=bool(latest_pred.is_synthetic),
                prediction_limitations=limitations,
                prediction_source="stored_prediction",
                predicted_at=latest_pred.predicted_at,
            )
        else:
            recent_count = int(
                db.scalar(
                    select(func.count(Detection.id)).where(
                        Detection.road_segment_id == segment.id
                    )
                )
                or 0
            )
            built = build_feature_record(
                segment,
                recent_detection_count=recent_count,
                observed_at=datetime.now(timezone.utc),
            )
            result = model_service.predict(built)
            entry = RoadSegmentRiskRead(
                road_segment_id=segment.id,
                code=segment.code,
                name=segment.name,
                corridor_name=segment.corridor_name,
                geometry=geometry,
                speed_limit_kmh=segment.speed_limit_kmh,
                habitat_type=segment.habitat_type,
                baseline_risk_level=segment.baseline_risk_level,
                historical_incident_count=segment.historical_incident_count,
                continent_code=segment.continent_code,
                country_code=segment.country_code,
                admin_region=segment.admin_region,
                district_name=segment.district_name,
                park_name=segment.park_name,
                prediction_id=None,
                risk_score=result.risk_score,
                risk_category=result.risk_category,  # type: ignore[arg-type]
                contributing_factors=result.contributing_factors,
                model_version=result.model_version,
                data_source=result.data_source,
                is_synthetic_model=result.is_synthetic_model,
                prediction_limitations=result.prediction_limitations,
                prediction_source="on_demand_baseline_inference",
                predicted_at=datetime.now(timezone.utc),
            )

        if risk_category is None or entry.risk_category.lower() == risk_category.lower():
            items.append(entry)

    return items
