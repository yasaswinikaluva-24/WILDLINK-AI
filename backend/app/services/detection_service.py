"""Service orchestrating secure image uploads, YOLO detection, DB storage, risk & alerts."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.ai.detector import (
    BaseAnimalDetector,
    DetectedAnimalObject,
    YoloModelUnavailableError,
    yolo_animal_detector,
)
from app.ai.feature_builder import normalize_species_and_weight
from app.models.camera import Camera
from app.models.detection import Detection
from app.models.road_segment import RoadSegment
from app.schemas.detection import (
    DetectedObjectRead,
    DetectionHistoryItem,
    DetectionHistoryResponse,
    DetectionUploadResponse,
)
from app.schemas.risk_prediction import (
    RiskPredictRequest,
    RiskPredictResponse,
    TimeOfDay,
    TrafficVolumeLevel,
    WeatherCondition,
)
from app.services.alert_service import maybe_create_detection_alert
from app.services.image_storage import save_uploaded_image
from app.services.risk_service import predict_segment_risk


def _resolve_location_context(
    db: Session,
    *,
    camera_id: int | None,
    road_segment_id: int | None,
) -> tuple[Camera | None, RoadSegment | None]:
    camera: Camera | None = None
    segment: RoadSegment | None = None

    if camera_id is not None:
        camera = db.get(Camera, camera_id)
        if camera is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Camera station with id={camera_id} was not found.",
            )

    if road_segment_id is not None:
        segment = db.get(RoadSegment, road_segment_id)
        if segment is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Road segment with id={road_segment_id} was not found.",
            )

    if camera is not None and segment is not None and camera.road_segment_id != segment.id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Camera id={camera.id} belongs to road_segment_id={camera.road_segment_id}, "
                f"not road_segment_id={segment.id}."
            ),
        )

    if camera is not None and segment is None:
        segment = db.get(RoadSegment, camera.road_segment_id)

    return camera, segment


def _select_primary_species(
    grouped: dict[str, list[DetectedAnimalObject]],
) -> tuple[str, int, float]:
    """Pick highest-hazard detected species (tie-broken by confidence & count)."""
    ranked = sorted(
        grouped.items(),
        key=lambda item: (
            normalize_species_and_weight(item[0])[1],
            max(obj.confidence for obj in item[1]),
            len(item[1]),
        ),
        reverse=True,
    )
    species, objects = ranked[0]
    total_count = sum(len(objs) for objs in grouped.values())
    max_conf = max(obj.confidence for obj in objects)
    return species, total_count, max_conf


async def process_image_detection_upload(
    db: Session,
    *,
    file: UploadFile,
    camera_id: int | None = None,
    road_segment_id: int | None = None,
    confidence_threshold: float | None = None,
    weather_condition: WeatherCondition | None = None,
    time_of_day: TimeOfDay | None = None,
    visibility_meters: int | None = None,
    traffic_volume_level: TrafficVolumeLevel | None = None,
    notes: str | None = None,
    reported_by: str | None = None,
    upload_dir: Path | None = None,
    detector: BaseAnimalDetector = yolo_animal_detector,
) -> DetectionUploadResponse:
    """Validate uploaded image, run YOLO detection, persist detections, and assess risk."""
    camera, segment = _resolve_location_context(
        db, camera_id=camera_id, road_segment_id=road_segment_id
    )

    saved = await save_uploaded_image(file, upload_dir=upload_dir)

    try:
        try:
            inference = detector.detect_image(
                saved.absolute_path,
                confidence_threshold=confidence_threshold,
            )
        except YoloModelUnavailableError as exc:
            saved.delete_persisted_copy()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        except Exception:
            saved.delete_persisted_copy()
            raise

        detected_reads = [
            DetectedObjectRead(
                raw_class_name=obj.raw_class_name,
                mapped_species=obj.mapped_species,
                confidence=obj.confidence,
                bbox=obj.bbox,
                is_supported_class=obj.is_supported_class,
                display_species_name=getattr(obj, "display_species_name", None),
                scientific_name=getattr(obj, "scientific_name", None),
                localization_confidence=getattr(obj, "localization_confidence", obj.confidence),
                species_confidence=getattr(obj, "species_confidence", obj.confidence),
                identification_status=getattr(obj, "identification_status", "identified"),
                face_bbox=getattr(obj, "face_bbox", None),
                top_candidates=getattr(obj, "top_candidates", []),
                uncertainty_reason=getattr(obj, "uncertainty_reason", None),
                is_illustration=getattr(obj, "is_illustration", False),
                quality_warnings=getattr(obj, "quality_warnings", []),
            )
            for obj in inference.detections
        ]
        total_animals = len(detected_reads)
        is_illustration = bool(getattr(inference, "is_illustration_detected", False))

        grouped: dict[str, list[DetectedAnimalObject]] = defaultdict(list)
        for obj in inference.detections:
            grouped[obj.mapped_species].append(obj)

        known_grouped = {
            k: v for k, v in grouped.items() if k not in {"unknown", "none_reported"}
        }

        stored_ids: list[int] = []
        primary_detection_id: int | None = None
        primary_species: str | None = None
        max_confidence: float | None = None
        observed_at = datetime.now(timezone.utc)

        # Illustrations must NEVER enter road wildlife telemetry or trigger risk alerts
        if total_animals > 0 and segment is not None and not is_illustration:
            select_pool = known_grouped if known_grouped else grouped
            primary_species, _, max_confidence = _select_primary_species(select_pool)
            provenance_note = (
                f"{notes} | " if notes else ""
            ) + (
                f"model={inference.model_name}, version={getattr(inference, 'model_version', 'multistage_v1')}"
            )
            for species_name, objects in grouped.items():
                best_conf = max(obj.confidence for obj in objects)
                bboxes = [obj.bbox for obj in objects]
                record = Detection(
                    source_type="image_upload",
                    camera_id=camera.id if camera else None,
                    road_segment_id=segment.id,
                    species=species_name,
                    animal_count=len(objects),
                    confidence=best_conf,
                    bbox_json=json.dumps(bboxes),
                    image_path=saved.storage_key,
                    latitude=camera.latitude if camera else segment.start_lat,
                    longitude=camera.longitude if camera else segment.start_lng,
                    notes=provenance_note,
                    reported_by=reported_by or "api_image_upload",
                    observed_at=observed_at,
                    continent_code=segment.continent_code,
                    country_code=segment.country_code,
                    admin_region=segment.admin_region,
                    district_name=segment.district_name,
                    park_name=segment.park_name,
                    is_synthetic=False,
                    data_source="multistage_wildlife_detection",
                )
                db.add(record)
                db.flush()
                stored_ids.append(record.id)
                if species_name == primary_species:
                    primary_detection_id = record.id

        risk_assessment: RiskPredictResponse | None = None
        if is_illustration:
            risk_note = (
                "Risk estimation and road-corridor persistence skipped: uploaded image was "
                "classified as an illustration or artwork rather than a field wildlife photograph."
            )
        elif total_animals == 0:
            risk_note = (
                "Risk estimation skipped because no animals were detected "
                f"above confidence threshold {inference.confidence_threshold:.2f}."
            )
        elif not known_grouped:
            risk_note = (
                "Risk estimation and automated alerting skipped: species identification returned "
                "insufficient visual evidence ('unknown')."
            )
        elif segment is None:
            risk_note = (
                "Road segment or camera station was not provided; risk estimation and database "
                "detection persistence skipped due to insufficient corridor context."
            )
        else:
            assert primary_species is not None
            risk_assessment = predict_segment_risk(
                db,
                RiskPredictRequest(
                    road_segment_id=segment.id,
                    detection_id=primary_detection_id,
                    weather_condition=weather_condition,
                    time_of_day=time_of_day,
                    visibility_meters=visibility_meters,
                    traffic_volume_level=traffic_volume_level,
                    species=primary_species,
                    animal_count=total_animals,
                    observed_at=observed_at,
                    persist=True,
                ),
                commit=False,
            )
            risk_note = (
                f"Integrated primary detection ({primary_species}, total_count={total_animals}) "
                f"into collision risk estimation for {segment.code}."
            )

        generated_alert = (
            None
            if is_illustration
            else maybe_create_detection_alert(
                db,
                road_segment=segment,
                primary_species=primary_species if known_grouped else None,
                total_animals_detected=total_animals,
                max_confidence=max_confidence,
                risk_assessment=risk_assessment,
                commit=False,
            )
        )

        if stored_ids or risk_assessment is not None or generated_alert is not None:
            try:
                db.commit()
            except Exception:
                db.rollback()
                saved.delete_persisted_copy()
                raise
    finally:
        saved.cleanup_inference_file()

    if is_illustration and total_animals > 0:
        message = (
            f"Illustration or artwork detected ({total_animals} subject(s)); "
            "flagged cleanly and excluded from wildlife corridor telemetry and alerts."
        )
    elif total_animals == 0:
        message = (
            f"Image validated and scanned safely; no animals detected "
            f"above confidence {inference.confidence_threshold:.2f}."
        )
        if inference.unsupported_classes_seen:
            message += (
                f" Unsupported classes encountered: {', '.join(inference.unsupported_classes_seen)}."
            )
    else:
        message = (
            f"Detected {total_animals} animal instance(s) across {len(grouped)} identified/unknown class(es)."
        )

    return DetectionUploadResponse(
        image_filename=saved.storage_filename,
        image_width=saved.width,
        image_height=saved.height,
        camera_id=camera.id if camera else None,
        road_segment_id=segment.id if segment else None,
        confidence_threshold=inference.confidence_threshold,
        total_animals_detected=total_animals,
        detected_objects=detected_reads,
        stored_detection_ids=stored_ids,
        ignored_non_animal_classes=inference.ignored_non_animal_classes,
        unsupported_classes_seen=inference.unsupported_classes_seen,
        model_name=inference.model_name,
        model_type=inference.model_type,
        stage1_model_name=getattr(inference, "stage1_model_name", None),
        stage2_model_name=getattr(inference, "stage2_model_name", None),
        model_version=getattr(inference, "model_version", "multistage_yoloe_bioclip_v1"),
        is_illustration_detected=is_illustration,
        illustration_confidence=getattr(inference, "illustration_confidence", 0.0),
        image_quality=getattr(inference, "image_quality", {}),
        pipeline_stage_summary=getattr(inference, "pipeline_stage_summary", ""),
        supported_classes=inference.supported_classes,
        detection_limitations=inference.limitations,
        risk_assessment=risk_assessment,
        risk_integration_note=risk_note,
        generated_alert=generated_alert,
        message=message,
    )


def list_detection_history(
    db: Session,
    *,
    limit: int = 50,
    offset: int = 0,
    road_segment_id: int | None = None,
    camera_id: int | None = None,
    species: str | None = None,
    source_type: str | None = None,
    include_synthetic: bool = True,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
) -> DetectionHistoryResponse:
    """Return paginated detection history without exposing internal server paths."""
    from app.services.geography_service import resolve_country_filter

    filters = []
    if road_segment_id is not None:
        filters.append(Detection.road_segment_id == road_segment_id)
    if camera_id is not None:
        filters.append(Detection.camera_id == camera_id)
    if species is not None:
        filters.append(Detection.species.ilike(species.strip()))
    if source_type is not None:
        filters.append(Detection.source_type == source_type)
    if not include_synthetic:
        filters.append(Detection.is_synthetic.is_(False))
    if continent_code:
        filters.append(Detection.continent_code == continent_code.strip().upper())
    if country_code:
        filters.append(Detection.country_code == resolve_country_filter(country_code))
    if admin_region and admin_region.strip():
        filters.append(Detection.admin_region.ilike(f"%{admin_region.strip()}%"))

    count_stmt = select(func.count(Detection.id))
    query_stmt = select(Detection)
    for condition in filters:
        count_stmt = count_stmt.where(condition)
        query_stmt = query_stmt.where(condition)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            query_stmt.order_by(desc(Detection.observed_at), desc(Detection.id))
            .offset(offset)
            .limit(limit)
        ).all()
    )

    items = [DetectionHistoryItem.model_validate(row) for row in rows]
    return DetectionHistoryResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )
