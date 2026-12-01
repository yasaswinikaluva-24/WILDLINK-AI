"""Transparent rule-based Prevention Intelligence service for WILDLINK AI (Module 6)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.ai.feature_builder import derive_time_of_day, normalize_species_and_weight
from app.config import settings
from app.models.detection import Detection
from app.models.incident import WildlifeIncident
from app.models.prevention import PreventionRecommendation
from app.models.risk_prediction import RiskPrediction
from app.models.road_segment import RoadSegment
from app.schemas.prevention import (
    EvidenceTier,
    PreventionAnalyzeResponse,
    PreventionListResponse,
    PreventionRecommendationRead,
    PreventionStatusUpdateRequest,
    PreventionSummaryResponse,
    PriorityLevel,
    SupportingEvidence,
)
from app.services.analytics_service import compute_hotspot_clusters
from app.services.incident_service import ensure_utc
from app.services.prevention_catalogue import INTERVENTION_CATALOGUE
from app.services.risk_service import DB_LEVEL_TO_CATEGORY

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "proposed": {"under_review", "approved", "dismissed"},
    "under_review": {"approved", "dismissed", "proposed"},
    "approved": {"implemented", "under_review", "dismissed"},
    "implemented": {"under_review"},
    "dismissed": {"under_review"},
}

GLOBAL_PREVENTION_LIMITATIONS: list[str] = [
    "Recommendations are decision-support assessments requiring human engineering and ecological review.",
    "No recommended intervention is claimed to guarantee elimination of wildlife-vehicle collisions.",
    "Recommendations backed by synthetic data, unverified reports, or synthetic-model scores are clearly separated from verified historical collision evidence.",
    "Interventions effective in one country or biome do not automatically suit all regions globally without local road-authority, species, and engineering evaluation.",
]


@dataclass(frozen=True)
class _CandidateRecommendation:
    intervention_code: str
    priority: PriorityLevel
    reason: str
    extra_limitations: tuple[str, ...] = ()


def _cap_priority_by_evidence(
    desired: PriorityLevel,
    evidence_tier: EvidenceTier,
) -> PriorityLevel:
    """Prevent synthetic-only or unverified-only signals from claiming Critical/High certainty."""
    if evidence_tier in {"verified_historical", "mixed_verified_and_model"}:
        return desired
    if desired in {"Critical", "High"}:
        return "Moderate"
    return desired


def _gather_segment_evidence(
    db: Session, segment: RoadSegment
) -> tuple[SupportingEvidence, dict[str, object]]:
    """Collect verified incidents, unverified reports, detections, hotspots, and risk predictions."""
    incidents = list(
        db.scalars(
            select(WildlifeIncident).where(
                WildlifeIncident.road_segment_id == segment.id,
                WildlifeIncident.status != "rejected",
            )
        ).all()
    )
    detections = list(
        db.scalars(
            select(Detection).where(Detection.road_segment_id == segment.id)
        ).all()
    )
    latest_risk = db.scalar(
        select(RiskPrediction)
        .where(RiskPrediction.road_segment_id == segment.id)
        .order_by(desc(RiskPrediction.predicted_at), desc(RiskPrediction.id))
        .limit(1)
    )

    verified_real_collisions = [
        i
        for i in incidents
        if i.status == "verified"
        and i.incident_type == "confirmed_collision"
        and not i.is_synthetic
    ]
    verified_real_sightings = [
        i
        for i in incidents
        if i.status == "verified"
        and i.incident_type in {"wildlife_sighting", "roadside_detection"}
        and not i.is_synthetic
    ]
    verified_synthetic_incidents = [
        i for i in incidents if i.status == "verified" and i.is_synthetic
    ]
    unverified_reports = [
        i for i in incidents if i.status in {"submitted", "under_review"}
    ]
    real_detections = [d for d in detections if not d.is_synthetic]
    synthetic_detections = [d for d in detections if d.is_synthetic]

    # Check historical verified hotspot clusters mapped to this segment
    verified_all_segments = list(
        db.scalars(
            select(WildlifeIncident).where(
                WildlifeIncident.status == "verified",
                WildlifeIncident.is_synthetic.is_(False),
            )
        ).all()
    )
    all_segments = list(db.scalars(select(RoadSegment)).all())
    clusters = compute_hotspot_clusters(
        verified_all_segments,
        all_segments,
        radius_meters=settings.hotspot_cluster_radius_meters,
    )
    segment_clusters = [
        c
        for c in clusters
        if c.nearest_road_segment_id == segment.id and c.incident_count >= 2
    ]

    low_light_count = 0
    for inc in verified_real_collisions + verified_real_sightings:
        tod = derive_time_of_day(ensure_utc(inc.incident_at))
        if tod in {"dawn", "dusk", "night"}:
            low_light_count += 1
    for det in real_detections:
        tod = derive_time_of_day(ensure_utc(det.observed_at))
        if tod in {"dawn", "dusk", "night"}:
            low_light_count += 1
    if latest_risk and latest_risk.time_of_day in {"dawn", "dusk", "night"}:
        low_light_count += 1

    observed_species_set: set[str] = set()
    for inc in verified_real_collisions + verified_real_sightings + unverified_reports:
        if inc.species and inc.species != "unknown":
            observed_species_set.add(inc.species)
    for det in real_detections + synthetic_detections:
        if det.species:
            observed_species_set.add(det.species)

    has_large_verified_wildlife = any(
        normalize_species_and_weight(inc.species)[1] >= 0.75
        for inc in verified_real_collisions + verified_real_sightings
    )
    has_large_detected_wildlife = any(
        normalize_species_and_weight(det.species)[1] >= 0.75
        for det in real_detections
    )

    risk_score = round(float(latest_risk.risk_score), 4) if latest_risk else None
    risk_category = (
        DB_LEVEL_TO_CATEGORY.get(latest_risk.risk_level.lower(), "Moderate")
        if latest_risk
        else None
    )
    is_synthetic_model = bool(latest_risk.is_synthetic) if latest_risk else True

    data_sources: list[str] = []
    if verified_real_collisions or verified_real_sightings:
        data_sources.append("verified_historical_incidents")
    if real_detections:
        data_sources.append("yolo_image_detections")
    if unverified_reports:
        data_sources.append("unverified_incident_reports")
    if latest_risk is not None:
        data_sources.append(latest_risk.data_source)
    if segment.is_synthetic or verified_synthetic_incidents or synthetic_detections:
        data_sources.append(segment.data_source)
    data_sources = sorted(set(data_sources))

    has_verified_real = len(verified_real_collisions) + len(verified_real_sightings) > 0
    has_real_det = len(real_detections) > 0
    has_unverified = len(unverified_reports) > 0
    has_synthetic_or_model = (
        latest_risk is not None
        or len(verified_synthetic_incidents) > 0
        or len(synthetic_detections) > 0
        or (segment.is_synthetic and segment.historical_incident_count >= 5)
    )

    if has_verified_real and (latest_risk is not None or has_real_det):
        evidence_tier: EvidenceTier = "mixed_verified_and_model"
    elif has_verified_real:
        evidence_tier = "verified_historical"
    elif has_real_det:
        evidence_tier = "mixed_verified_and_model"
    elif has_unverified and not has_synthetic_or_model:
        evidence_tier = "unverified_reports_only"
    elif (
        (latest_risk is not None and (risk_score or 0.0) >= 0.45)
        or len(verified_synthetic_incidents) > 0
        or len(synthetic_detections) > 0
        or (segment.historical_incident_count >= 5 and segment.baseline_risk_level in {"high", "critical"})
    ):
        evidence_tier = "synthetic_or_model_only"
    elif has_unverified:
        evidence_tier = "unverified_reports_only"
    else:
        evidence_tier = "insufficient_evidence"

    evidence = SupportingEvidence(
        evidence_tier=evidence_tier,
        verified_real_collisions=len(verified_real_collisions),
        verified_real_sightings=len(verified_real_sightings),
        verified_synthetic_incidents=len(verified_synthetic_incidents),
        unverified_reports=len(unverified_reports),
        real_detections=len(real_detections),
        synthetic_detections=len(synthetic_detections),
        hotspot_clusters_near_segment=len(segment_clusters),
        latest_risk_score=risk_score,
        latest_risk_category=risk_category,
        is_synthetic_risk_model=is_synthetic_model,
        observed_species=sorted(observed_species_set),
        low_light_event_count=low_light_count,
        data_sources=data_sources,
    )

    context = {
        "latest_risk": latest_risk,
        "has_large_verified_wildlife": has_large_verified_wildlife,
        "has_large_detected_wildlife": has_large_detected_wildlife,
        "segment_clusters": segment_clusters,
    }
    return evidence, context


def _evaluate_rules(
    segment: RoadSegment,
    evidence: SupportingEvidence,
    context: dict[str, object],
) -> list[_CandidateRecommendation]:
    """Apply transparent, auditable rules to select candidate prevention assessments."""
    tier = evidence.evidence_tier
    if tier == "insufficient_evidence":
        return [
            _CandidateRecommendation(
                intervention_code="insufficient_evidence_advisory",
                priority="Low",
                reason=(
                    f"Segment {segment.code} currently has 0 verified real incidents, "
                    "0 image detections, and insufficient contextual risk evidence to justify "
                    "physical or traffic interventions."
                ),
            )
        ]

    candidates: list[_CandidateRecommendation] = []
    latest_risk: RiskPrediction | None = context["latest_risk"]  # type: ignore[assignment]
    has_large_verified: bool = bool(context["has_large_verified_wildlife"])
    has_large_detected: bool = bool(context["has_large_detected_wildlife"])

    risk_score = evidence.latest_risk_score or 0.0
    verified_total = evidence.verified_real_collisions + evidence.verified_real_sightings
    total_detections = evidence.real_detections + evidence.synthetic_detections

    tier_extra_limits: list[str] = []
    if tier == "synthetic_or_model_only":
        tier_extra_limits.append(
            "Derived from synthetic development data and/or synthetic-trained risk model scores only; priority is capped until verified field data is recorded."
        )
    elif tier == "unverified_reports_only":
        tier_extra_limits.append(
            "Triggered by unverified community/submitted reports only; does not treat unverified reports as confirmed collisions."
        )
    elif tier == "mixed_verified_and_model":
        tier_extra_limits.append(
            "Combines real verified field records/detections with synthetic-model risk scores; risk model outputs remain unvalidated forecasts."
        )

    # 1. Speed management assessment
    if (
        segment.speed_limit_kmh >= 60
        or (
            segment.speed_limit_kmh >= 50
            and (evidence.verified_real_collisions >= 1 or risk_score >= 0.55)
        )
    ):
        desired: PriorityLevel = (
            "Critical"
            if (evidence.verified_real_collisions >= 2 and segment.speed_limit_kmh >= 60)
            else ("High" if (evidence.verified_real_collisions >= 1 or risk_score >= 0.70) else "Moderate")
        )
        candidates.append(
            _CandidateRecommendation(
                intervention_code="speed_management_assessment",
                priority=_cap_priority_by_evidence(desired, tier),
                reason=(
                    f"Posted speed limit is {segment.speed_limit_kmh} km/h with "
                    f"{evidence.verified_real_collisions} verified collision(s) and "
                    f"situational risk score {risk_score:.2f}."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 2. Wildlife warning signage assessment
    if (
        verified_total >= 1
        or total_detections >= 1
        or risk_score >= 0.50
        or evidence.unverified_reports >= 2
    ):
        desired = (
            "High"
            if (evidence.verified_real_collisions >= 1 or has_large_verified or has_large_detected)
            else "Moderate"
        )
        candidates.append(
            _CandidateRecommendation(
                intervention_code="wildlife_warning_signage_assessment",
                priority=_cap_priority_by_evidence(desired, tier),
                reason=(
                    f"Activity observed across {verified_total} verified incident(s), "
                    f"{total_detections} detection(s), and {evidence.unverified_reports} pending report(s)."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 3. Night-time visibility & road lighting assessment
    low_vis = (
        latest_risk is not None
        and (
            (latest_risk.visibility_meters is not None and latest_risk.visibility_meters <= 200)
            or latest_risk.weather_condition in {"fog", "storm"}
        )
    )
    if evidence.low_light_event_count >= 1 or low_vis:
        desired = (
            "High"
            if (evidence.verified_real_collisions >= 1 and evidence.low_light_event_count >= 1)
            else "Moderate"
        )
        candidates.append(
            _CandidateRecommendation(
                intervention_code="nighttime_lighting_visibility_assessment",
                priority=_cap_priority_by_evidence(desired, tier),
                reason=(
                    f"Recorded {evidence.low_light_event_count} dawn/dusk/night observation(s) "
                    + (
                        f"with {latest_risk.weather_condition or 'clear'} weather and "
                        f"{latest_risk.visibility_meters or 'n/a'}m visibility."
                        if latest_risk
                        else "during low-light crossing hours."
                    )
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 4. Wildlife crossing feasibility (STRICTLY requires verified real evidence, never synthetic-only)
    if (
        evidence.verified_real_collisions >= 2
        or (evidence.verified_real_collisions >= 1 and has_large_verified)
        or (evidence.hotspot_clusters_near_segment >= 1 and verified_total >= 2)
    ):
        desired = (
            "Critical"
            if (evidence.verified_real_collisions >= 2 and has_large_verified)
            else "High"
        )
        candidates.append(
            _CandidateRecommendation(
                intervention_code="wildlife_crossing_feasibility",
                priority=_cap_priority_by_evidence(desired, tier),
                reason=(
                    f"Verified field evidence shows {evidence.verified_real_collisions} confirmed collision(s), "
                    f"{evidence.verified_real_sightings} verified sighting(s), and "
                    f"{evidence.hotspot_clusters_near_segment} verified spatial cluster(s); warrants feasibility study."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 5. Fencing feasibility & maintenance assessment (STRICTLY requires verified collisions)
    if evidence.verified_real_collisions >= 2 and segment.speed_limit_kmh >= 50:
        candidates.append(
            _CandidateRecommendation(
                intervention_code="fencing_feasibility_assessment",
                priority=_cap_priority_by_evidence("High", tier),
                reason=(
                    f"Multiple verified collisions ({evidence.verified_real_collisions}) along a "
                    f"{segment.speed_limit_kmh} km/h corridor warrant evaluating barrier and maintenance feasibility."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 6. Habitat connectivity & movement assessment
    wooded_habitats = {
        "dense_woodland",
        "tropical_dry_deciduous",
        "riparian_grassland",
        "forest_corridor",
    }
    if segment.habitat_type in wooded_habitats and (
        verified_total >= 1 or total_detections >= 1 or risk_score >= 0.55
    ):
        candidates.append(
            _CandidateRecommendation(
                intervention_code="habitat_movement_assessment",
                priority=_cap_priority_by_evidence("Moderate", tier),
                reason=(
                    f"Corridor traverses '{segment.habitat_type}' habitat with observed wildlife "
                    f"species ({', '.join(evidence.observed_species) or 'unspecified'})."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 7. Roadside vegetation management assessment
    if segment.habitat_type in {
        "dense_woodland",
        "tropical_dry_deciduous",
        "riparian_grassland",
    } and (low_vis or segment.baseline_risk_level in {"high", "critical"}):
        candidates.append(
            _CandidateRecommendation(
                intervention_code="roadside_vegetation_management_assessment",
                priority=_cap_priority_by_evidence("Moderate", tier),
                reason=(
                    f"Dense '{segment.habitat_type}' verge paired with reduced visibility or "
                    f"'{segment.baseline_risk_level}' baseline corridor classification."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 8. Hotspot additional monitoring
    if (
        evidence.hotspot_clusters_near_segment >= 1
        or total_detections >= 2
        or evidence.unverified_reports >= 2
    ):
        desired = "High" if evidence.hotspot_clusters_near_segment >= 1 else "Moderate"
        candidates.append(
            _CandidateRecommendation(
                intervention_code="hotspot_additional_monitoring",
                priority=_cap_priority_by_evidence(desired, tier),
                reason=(
                    f"Detected cluster/activity signal ({evidence.hotspot_clusters_near_segment} "
                    f"verified hotspot cluster(s), {total_detections} detection(s), "
                    f"{evidence.unverified_reports} unverified report(s)) supports targeted monitoring."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 9. Community awareness measures
    if (
        evidence.unverified_reports >= 1
        or evidence.verified_real_sightings >= 1
        or segment.historical_incident_count >= 5
    ):
        candidates.append(
            _CandidateRecommendation(
                intervention_code="community_awareness_measures",
                priority=_cap_priority_by_evidence("Low", tier),
                reason=(
                    f"Community/ranger reporting activity ({evidence.unverified_reports} pending, "
                    f"{evidence.verified_real_sightings} verified sightings) indicates local corridor exposure."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    # 10. Seasonal wildlife monitoring (fallback/baseline monitoring when some evidence exists)
    if not candidates or total_detections >= 1 or verified_total >= 1 or risk_score >= 0.45:
        candidates.append(
            _CandidateRecommendation(
                intervention_code="seasonal_wildlife_monitoring",
                priority=_cap_priority_by_evidence("Low", tier),
                reason=(
                    "Ongoing structured monitoring helps distinguish seasonal migration spikes from "
                    "isolated sightings before major corridor changes."
                ),
                extra_limitations=tuple(tier_extra_limits),
            )
        )

    return candidates


def _serialize_recommendation(
    rec: PreventionRecommendation, segment: RoadSegment | None = None
) -> PreventionRecommendationRead:
    seg = segment or rec.road_segment
    data = PreventionRecommendationRead.model_validate(rec)
    if seg is not None:
        data.road_segment_code = seg.code
        data.road_segment_name = seg.name
        data.continent_code = seg.continent_code
        data.country_code = seg.country_code
        data.admin_region = seg.admin_region
        data.district_name = seg.district_name
        data.park_name = seg.park_name
    return data


def analyze_road_segment_prevention(
    db: Session, road_segment_id: int
) -> PreventionAnalyzeResponse:
    """Analyze segment evidence and upsert rule-based recommendations without duplication."""
    segment = db.get(RoadSegment, road_segment_id)
    if segment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Road segment with id={road_segment_id} was not found.",
        )

    evidence, context = _gather_segment_evidence(db, segment)
    candidates = _evaluate_rules(segment, evidence, context)

    existing_rows = list(
        db.scalars(
            select(PreventionRecommendation).where(
                PreventionRecommendation.road_segment_id == segment.id
            )
        ).all()
    )
    by_code = {row.intervention_code: row for row in existing_rows}

    # If real/model evidence now exists, supersede any old proposed insufficient_evidence_advisory
    has_concrete = any(
        c.intervention_code != "insufficient_evidence_advisory" for c in candidates
    )
    if has_concrete and "insufficient_evidence_advisory" in by_code:
        advisory_row = by_code["insufficient_evidence_advisory"]
        if advisory_row.status in {"proposed", "under_review"}:
            advisory_row.status = "dismissed"
            advisory_row.review_notes = (
                "Superseded automatically after additional segment evidence became available."
            )
            advisory_row.reviewed_at = datetime.now(timezone.utc)

    now_utc = datetime.now(timezone.utc)
    is_synthetic_basis = evidence.evidence_tier in {
        "synthetic_or_model_only",
        "insufficient_evidence",
    }
    evidence_json = json.dumps(evidence.model_dump())

    created_count = 0
    updated_count = 0
    skipped_dismissed_count = 0
    resulting_rows: list[PreventionRecommendation] = []

    for candidate in candidates:
        template = INTERVENTION_CATALOGUE[candidate.intervention_code]
        merged_limits = list(
            dict.fromkeys(
                list(template.standard_limitations)
                + list(candidate.extra_limitations)
                + GLOBAL_PREVENTION_LIMITATIONS
            )
        )
        limits_json = json.dumps(merged_limits)

        existing = by_code.get(candidate.intervention_code)
        if existing is not None:
            if existing.status == "dismissed":
                skipped_dismissed_count += 1
                resulting_rows.append(existing)
                continue

            existing.category = template.category
            existing.title = template.title
            existing.description = template.description
            existing.reason = candidate.reason
            existing.supporting_evidence_json = evidence_json
            existing.priority = candidate.priority
            existing.suggested_next_action = template.suggested_next_action
            existing.limitations_json = limits_json
            existing.requires_human_review = True
            existing.evidence_tier = evidence.evidence_tier
            existing.is_synthetic_basis = is_synthetic_basis
            existing.analysis_runs += 1
            existing.last_analyzed_at = now_utc
            updated_count += 1
            resulting_rows.append(existing)
        else:
            created = PreventionRecommendation(
                road_segment_id=segment.id,
                intervention_code=template.code,
                category=template.category,
                title=template.title,
                description=template.description,
                reason=candidate.reason,
                supporting_evidence_json=evidence_json,
                priority=candidate.priority,
                suggested_next_action=template.suggested_next_action,
                limitations_json=limits_json,
                requires_human_review=True,
                evidence_tier=evidence.evidence_tier,
                is_synthetic_basis=is_synthetic_basis,
                status="proposed",
                analysis_runs=1,
                last_analyzed_at=now_utc,
            )
            db.add(created)
            db.flush()
            created_count += 1
            resulting_rows.append(created)

    db.commit()
    for row in resulting_rows:
        db.refresh(row)

    return PreventionAnalyzeResponse(
        road_segment_id=segment.id,
        road_segment_code=segment.code,
        road_segment_name=segment.name,
        evidence_summary=evidence,
        created_count=created_count,
        updated_count=updated_count,
        skipped_dismissed_count=skipped_dismissed_count,
        recommendations=[_serialize_recommendation(r, segment) for r in resulting_rows],
        limitations=list(GLOBAL_PREVENTION_LIMITATIONS),
    )


def list_prevention_recommendations(
    db: Session,
    *,
    limit: int = 50,
    offset: int = 0,
    road_segment_id: int | None = None,
    priority: str | None = None,
    category: str | None = None,
    status_filter: str | None = None,
    evidence_tier: str | None = None,
    include_synthetic_only: bool = True,
    search: str | None = None,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    park_name: str | None = None,
) -> PreventionListResponse:
    """Retrieve filtered, paginated prevention recommendations from SQLite."""
    from app.services.geography_service import resolve_country_filter

    conditions = []
    if road_segment_id is not None:
        conditions.append(PreventionRecommendation.road_segment_id == road_segment_id)
    if priority is not None:
        conditions.append(PreventionRecommendation.priority == priority)
    if category is not None:
        conditions.append(PreventionRecommendation.category == category)
    if status_filter is not None:
        conditions.append(PreventionRecommendation.status == status_filter)
    if evidence_tier is not None:
        conditions.append(PreventionRecommendation.evidence_tier == evidence_tier)
    if not include_synthetic_only:
        conditions.append(PreventionRecommendation.is_synthetic_basis.is_(False))
    if continent_code:
        conditions.append(RoadSegment.continent_code == continent_code.strip().upper())
    if country_code:
        conditions.append(RoadSegment.country_code == resolve_country_filter(country_code))
    if admin_region and admin_region.strip():
        conditions.append(RoadSegment.admin_region.ilike(f"%{admin_region.strip()}%"))
    if park_name and park_name.strip():
        conditions.append(RoadSegment.park_name.ilike(f"%{park_name.strip()}%"))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                PreventionRecommendation.title.ilike(pattern),
                PreventionRecommendation.reason.ilike(pattern),
                PreventionRecommendation.category.ilike(pattern),
            )
        )

    count_stmt = select(func.count(PreventionRecommendation.id)).join(
        RoadSegment, PreventionRecommendation.road_segment_id == RoadSegment.id
    )
    query_stmt = select(PreventionRecommendation).join(
        RoadSegment, PreventionRecommendation.road_segment_id == RoadSegment.id
    )
    for cond in conditions:
        count_stmt = count_stmt.where(cond)
        query_stmt = query_stmt.where(cond)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            query_stmt.options(selectinload(PreventionRecommendation.road_segment))
            .order_by(
                desc(PreventionRecommendation.last_analyzed_at),
                desc(PreventionRecommendation.id),
            )
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return PreventionListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[_serialize_recommendation(r) for r in rows],
    )


def get_prevention_recommendation_by_id(
    db: Session, recommendation_id: int
) -> PreventionRecommendationRead:
    rec = db.scalar(
        select(PreventionRecommendation)
        .options(selectinload(PreventionRecommendation.road_segment))
        .where(PreventionRecommendation.id == recommendation_id)
    )
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Prevention recommendation with id={recommendation_id} was not found.",
        )
    return _serialize_recommendation(rec)


def update_prevention_recommendation_status(
    db: Session,
    recommendation_id: int,
    payload: PreventionStatusUpdateRequest,
) -> PreventionRecommendationRead:
    """Validate status transition and record human-review audit details."""
    rec = db.get(PreventionRecommendation, recommendation_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Prevention recommendation with id={recommendation_id} was not found.",
        )

    allowed_next = ALLOWED_STATUS_TRANSITIONS.get(rec.status, set())
    if payload.status != rec.status and payload.status not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid status transition from '{rec.status}' to '{payload.status}'. "
                f"Allowed transitions: {sorted(allowed_next)}."
            ),
        )

    rec.status = payload.status
    rec.reviewed_by = payload.reviewed_by.strip()
    rec.review_notes = payload.review_notes
    rec.reviewed_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(rec)
    return _serialize_recommendation(rec)


def get_prevention_summary(
    db: Session,
    *,
    include_synthetic_only: bool = True,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
) -> PreventionSummaryResponse:
    """Compute real DB-backed summary statistics for prevention recommendations."""
    from app.services.geography_service import resolve_country_filter

    stmt = (
        select(PreventionRecommendation)
        .join(RoadSegment, PreventionRecommendation.road_segment_id == RoadSegment.id)
        .options(selectinload(PreventionRecommendation.road_segment))
    )
    if continent_code:
        stmt = stmt.where(RoadSegment.continent_code == continent_code.strip().upper())
    if country_code:
        stmt = stmt.where(RoadSegment.country_code == resolve_country_filter(country_code))
    if admin_region and admin_region.strip():
        stmt = stmt.where(RoadSegment.admin_region.ilike(f"%{admin_region.strip()}%"))

    rows = list(db.scalars(stmt).all())
    scoped = [
        r for r in rows if include_synthetic_only or not r.is_synthetic_basis
    ]

    priority_breakdown = {"Low": 0, "Moderate": 0, "High": 0, "Critical": 0}
    status_breakdown = {
        "proposed": 0,
        "under_review": 0,
        "approved": 0,
        "implemented": 0,
        "dismissed": 0,
    }
    category_breakdown: dict[str, int] = {}
    evidence_tier_breakdown: dict[str, int] = {
        "verified_historical": 0,
        "mixed_verified_and_model": 0,
        "unverified_reports_only": 0,
        "synthetic_or_model_only": 0,
        "insufficient_evidence": 0,
    }

    segment_ids: set[int] = set()
    for rec in scoped:
        segment_ids.add(rec.road_segment_id)
        priority_breakdown[rec.priority] = priority_breakdown.get(rec.priority, 0) + 1
        status_breakdown[rec.status] = status_breakdown.get(rec.status, 0) + 1
        category_breakdown[rec.category] = category_breakdown.get(rec.category, 0) + 1
        evidence_tier_breakdown[rec.evidence_tier] = (
            evidence_tier_breakdown.get(rec.evidence_tier, 0) + 1
        )

    verified_backed = (
        evidence_tier_breakdown["verified_historical"]
        + evidence_tier_breakdown["mixed_verified_and_model"]
    )
    pending_review = status_breakdown["proposed"] + status_breakdown["under_review"]

    return PreventionSummaryResponse(
        total_recommendations=len(scoped),
        segments_with_recommendations=len(segment_ids),
        verified_evidence_backed_count=verified_backed,
        synthetic_or_model_only_count=evidence_tier_breakdown["synthetic_or_model_only"],
        unverified_only_count=evidence_tier_breakdown["unverified_reports_only"],
        insufficient_evidence_count=evidence_tier_breakdown["insufficient_evidence"],
        pending_human_review_count=pending_review,
        priority_breakdown=priority_breakdown,
        status_breakdown=status_breakdown,
        category_breakdown=category_breakdown,
        evidence_tier_breakdown=evidence_tier_breakdown,
        limitations=list(GLOBAL_PREVENTION_LIMITATIONS),
    )
