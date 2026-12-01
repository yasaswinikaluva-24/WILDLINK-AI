"""Root router for API v1 endpoints."""

from fastapi import APIRouter

from app.api.v1.analytics import router as analytics_router
from app.api.v1.cameras import router as cameras_router
from app.api.v1.detections import router as detections_router
from app.api.v1.geography import router as geography_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.integrations import router as integrations_router
from app.api.v1.prevention import router as prevention_router
from app.api.v1.risk import router as risk_router
from app.api.v1.road_segments import router as road_segments_router

api_v1_router = APIRouter()
api_v1_router.include_router(cameras_router)
api_v1_router.include_router(road_segments_router)
api_v1_router.include_router(risk_router)
api_v1_router.include_router(detections_router)
api_v1_router.include_router(incidents_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(prevention_router)
api_v1_router.include_router(geography_router)
api_v1_router.include_router(integrations_router)
