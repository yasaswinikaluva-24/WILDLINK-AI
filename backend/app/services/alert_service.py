"""Alert evaluation and creation service for automated wildlife detections."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.ai.feature_builder import normalize_species_and_weight
from app.config import settings
from app.models.alert import Alert
from app.models.road_segment import RoadSegment
from app.schemas.detection import GeneratedAlertSummary
from app.schemas.risk_prediction import RiskPredictResponse


def maybe_create_detection_alert(
    db: Session,
    *,
    road_segment: RoadSegment | None,
    primary_species: str | None,
    total_animals_detected: int,
    max_confidence: float | None,
    risk_assessment: RiskPredictResponse | None,
    commit: bool = True,
) -> GeneratedAlertSummary | None:
    """Create an automated alert only when meaningful, configured thresholds are met.

    Generated alerts represent situational warnings derived from automated detection
    and/or risk estimation — NEVER verified wildlife-vehicle collision incidents.
    """
    if (
        road_segment is None
        or primary_species is None
        or primary_species in {"unknown", "none_reported"}
        or total_animals_detected <= 0
        or max_confidence is None
    ):
        return None

    if max_confidence < settings.alert_min_confidence:
        return None

    _, species_weight, _, _ = normalize_species_and_weight(primary_species)
    risk_score = risk_assessment.risk_score if risk_assessment is not None else 0.0
    risk_category = risk_assessment.risk_category if risk_assessment is not None else "Moderate"

    high_risk_triggered = (
        risk_assessment is not None and risk_score >= settings.alert_risk_threshold
    )
    large_wildlife_triggered = species_weight >= 0.75

    if not (high_risk_triggered or large_wildlife_triggered):
        return None

    severity = (
        "critical"
        if risk_category == "Critical"
        else ("high" if (risk_category == "High" or large_wildlife_triggered) else "medium")
    )
    title = (
        f"[AUTOMATED DETECTION ALERT] {primary_species} sighted on {road_segment.code} "
        f"(Risk: {risk_category})"
    )
    message = (
        f"Automated alert generated from YOLO image detection and situational risk estimation "
        f"(NOT a verified collision incident). Detected {total_animals_detected} animal(s) "
        f"(primary match: {primary_species}, max confidence: {max_confidence:.2f}) on "
        f"{road_segment.name}. Situational risk score: {risk_score:.2f} ({risk_category})."
    )

    alert = Alert(
        road_segment_id=road_segment.id,
        risk_prediction_id=risk_assessment.prediction_id if risk_assessment else None,
        severity=severity,
        title=title,
        message=message,
        status="active",
        is_synthetic=False,
        data_source="yolo_automated_detection_alert",
        created_at=datetime.now(timezone.utc),
    )
    db.add(alert)
    db.flush()
    if commit:
        db.commit()
        db.refresh(alert)

    return GeneratedAlertSummary(
        alert_id=alert.id,
        severity=alert.severity,
        title=alert.title,
        message=alert.message,
        status=alert.status,
        is_verified_collision_incident=False,
        created_at=alert.created_at,
    )
