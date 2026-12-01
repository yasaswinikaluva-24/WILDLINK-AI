"""API routes for wildlife image uploads, YOLO detection, and detection history."""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.detection import (
    DetectionHistoryResponse,
    DetectionSourceType,
    DetectionUploadResponse,
)
from app.schemas.risk_prediction import (
    TimeOfDay,
    TrafficVolumeLevel,
    WeatherCondition,
)
from app.services.detection_service import (
    list_detection_history,
    process_image_detection_upload,
)

router = APIRouter(prefix="/detections", tags=["Wildlife Detections"])


@router.post("/upload", response_model=DetectionUploadResponse)
async def upload_wildlife_image(
    file: UploadFile = File(..., description="Roadside wildlife image (.jpg, .jpeg, .png, .webp)"),
    camera_id: int | None = Form(default=None, ge=1),
    road_segment_id: int | None = Form(default=None, ge=1),
    confidence_threshold: float | None = Form(default=None, ge=0.05, le=0.99),
    weather_condition: WeatherCondition | None = Form(default=None),
    time_of_day: TimeOfDay | None = Form(default=None),
    visibility_meters: int | None = Form(default=None, ge=0, le=50000),
    traffic_volume_level: TrafficVolumeLevel | None = Form(default=None),
    notes: str | None = Form(default=None, max_length=1000),
    reported_by: str | None = Form(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> DetectionUploadResponse:
    """Validate an uploaded image, run YOLO animal detection, store detections, and assess risk."""
    return await process_image_detection_upload(
        db,
        file=file,
        camera_id=camera_id,
        road_segment_id=road_segment_id,
        confidence_threshold=confidence_threshold,
        weather_condition=weather_condition,
        time_of_day=time_of_day,
        visibility_meters=visibility_meters,
        traffic_volume_level=traffic_volume_level,
        notes=notes,
        reported_by=reported_by,
    )


@router.get("", response_model=DetectionHistoryResponse)
def get_detection_history(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    road_segment_id: int | None = Query(default=None, ge=1),
    camera_id: int | None = Query(default=None, ge=1),
    species: str | None = Query(default=None, max_length=64),
    source_type: DetectionSourceType | None = Query(default=None),
    include_synthetic: bool = Query(default=True),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
) -> DetectionHistoryResponse:
    """Retrieve stored wildlife detection history (image uploads, manual reports, seed records)."""
    return list_detection_history(
        db,
        limit=limit,
        offset=offset,
        road_segment_id=road_segment_id,
        camera_id=camera_id,
        species=species,
        source_type=source_type,
        include_synthetic=include_synthetic,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
    )
