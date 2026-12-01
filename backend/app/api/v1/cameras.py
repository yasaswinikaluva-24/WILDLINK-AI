"""API routes for roadside monitoring camera stations."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.camera import Camera
from app.schemas.camera import CameraRead

router = APIRouter(prefix="/cameras", tags=["Cameras"])


@router.get("", response_model=list[CameraRead])
def list_cameras(
    status: str | None = Query(default=None, description="Filter by camera status"),
    road_segment_id: int | None = Query(
        default=None, ge=1, description="Filter by associated road segment ID"
    ),
    db: Session = Depends(get_db),
) -> list[Camera]:
    """Return registered roadside monitoring stations."""
    stmt = select(Camera).order_by(Camera.id)
    if status is not None:
        stmt = stmt.where(Camera.status == status)
    if road_segment_id is not None:
        stmt = stmt.where(Camera.road_segment_id == road_segment_id)
    return list(db.scalars(stmt).all())
