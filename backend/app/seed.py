"""Seed utility for loading clearly labelled synthetic sample data into SQLite."""

import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Alert, Camera, Detection, RiskPrediction, RoadSegment


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def seed_sample_data(db: Session, dataset_path: Path | None = None) -> bool:
    """Populate SQLite with synthetic sample records if road_segments is empty.

    Returns True if seeding was performed, False if data already existed.
    """
    existing_count = db.scalar(select(func.count(RoadSegment.id))) or 0
    if existing_count > 0:
        ensure_global_reference_data(db)
        return False

    source_path = dataset_path or settings.sample_dataset_path
    if not source_path.exists():
        return False

    with source_path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)

    segment_by_code: dict[str, RoadSegment] = {}
    for item in payload.get("road_segments", []):
        segment = RoadSegment(
            code=item["code"],
            name=item["name"],
            corridor_name=item["corridor_name"],
            start_lat=item["start_lat"],
            start_lng=item["start_lng"],
            end_lat=item["end_lat"],
            end_lng=item["end_lng"],
            geometry_json=json.dumps(item["geometry"]),
            speed_limit_kmh=item["speed_limit_kmh"],
            habitat_type=item["habitat_type"],
            baseline_risk_level=item["baseline_risk_level"],
            historical_incident_count=item["historical_incident_count"],
            is_synthetic=item.get("is_synthetic", True),
            data_source=item.get("data_source", "synthetic_dev_seed"),
        )
        db.add(segment)
        db.flush()
        segment_by_code[segment.code] = segment

    camera_by_code: dict[str, Camera] = {}
    for item in payload.get("cameras", []):
        segment = segment_by_code[item["road_segment_code"]]
        camera = Camera(
            camera_code=item["camera_code"],
            name=item["name"],
            road_segment_id=segment.id,
            latitude=item["latitude"],
            longitude=item["longitude"],
            capture_mode=item["capture_mode"],
            status=item["status"],
            notes=item.get("notes"),
            is_synthetic=item.get("is_synthetic", True),
            data_source=item.get("data_source", "synthetic_dev_seed"),
        )
        db.add(camera)
        db.flush()
        camera_by_code[camera.camera_code] = camera

    seeded_detections: list[Detection] = []
    for item in payload.get("detections", []):
        segment = segment_by_code[item["road_segment_code"]]
        camera_code = item.get("camera_code")
        camera = camera_by_code.get(camera_code) if camera_code else None
        bbox = item.get("bbox")
        detection = Detection(
            source_type=item["source_type"],
            camera_id=camera.id if camera else None,
            road_segment_id=segment.id,
            species=item["species"],
            animal_count=item["animal_count"],
            confidence=item.get("confidence"),
            bbox_json=json.dumps(bbox) if bbox is not None else None,
            image_path=item.get("image_path"),
            latitude=item.get("latitude"),
            longitude=item.get("longitude"),
            notes=item.get("notes"),
            reported_by=item.get("reported_by"),
            observed_at=_parse_iso_datetime(item.get("observed_at")),
            is_synthetic=item.get("is_synthetic", True),
            data_source=item.get("data_source", "synthetic_dev_seed"),
        )
        db.add(detection)
        db.flush()
        seeded_detections.append(detection)

    seeded_predictions: list[RiskPrediction] = []
    for item in payload.get("risk_predictions", []):
        segment = segment_by_code[item["road_segment_code"]]
        detection_idx = item.get("detection_index")
        detection = (
            seeded_detections[detection_idx]
            if detection_idx is not None and detection_idx < len(seeded_detections)
            else None
        )
        factors = item.get("contributing_factors")
        prediction = RiskPrediction(
            road_segment_id=segment.id,
            detection_id=detection.id if detection else None,
            risk_score=item["risk_score"],
            risk_level=item["risk_level"],
            weather_condition=item.get("weather_condition"),
            time_of_day=item.get("time_of_day"),
            visibility_meters=item.get("visibility_meters"),
            model_version=item.get("model_version", "unassigned"),
            contributing_factors_json=json.dumps(factors) if factors is not None else None,
            is_synthetic=item.get("is_synthetic", True),
            data_source=item.get("data_source", "synthetic_dev_seed"),
            predicted_at=_parse_iso_datetime(item.get("predicted_at")),
        )
        db.add(prediction)
        db.flush()
        seeded_predictions.append(prediction)

    for item in payload.get("alerts", []):
        segment = segment_by_code[item["road_segment_code"]]
        pred_idx = item.get("risk_prediction_index")
        prediction = (
            seeded_predictions[pred_idx]
            if pred_idx is not None and pred_idx < len(seeded_predictions)
            else None
        )
        alert = Alert(
            road_segment_id=segment.id,
            risk_prediction_id=prediction.id if prediction else None,
            severity=item["severity"],
            title=item["title"],
            message=item["message"],
            status=item.get("status", "active"),
            is_synthetic=item.get("is_synthetic", True),
            data_source=item.get("data_source", "synthetic_dev_seed"),
        )
        db.add(alert)

    db.commit()
    ensure_global_reference_data(db)
    return True


def ensure_global_reference_data(db: Session) -> None:
    """Populate global reference hierarchy and lawful dataset source registry idempotently."""
    from app.services.geography_service import ensure_global_reference_geography
    from app.services.importer_service import ensure_default_dataset_sources

    ensure_global_reference_geography(db)
    ensure_default_dataset_sources(db)
