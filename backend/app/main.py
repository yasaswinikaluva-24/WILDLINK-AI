"""FastAPI application entrypoint for WILDLINK AI."""

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.detector import YoloModelUnavailableError, yolo_animal_detector
from app.ai.risk_model import risk_model_service
from app.api.v1.router import api_v1_router
from app.config import settings, validate_cors_origins
from app.database import (
    SessionLocal,
    get_db,
    init_db,
    validate_production_database_url,
)
from app.schemas.health import HealthResponse
from app.seed import ensure_global_reference_data, seed_sample_data
from app.services.risk_service import ensure_risk_model_ready

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("wildlink.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize DB schema, optional dev seed, risk model, and optional YOLO preload."""
    init_db()
    with SessionLocal() as db:
        ensure_global_reference_data(db)
        if settings.seed_sample_data_on_startup:
            seeded = seed_sample_data(db)
            if seeded:
                logger.info("Seeded synthetic sample dataset into empty database.")
    ensure_risk_model_ready()
    if settings.yolo_preload_on_startup:
        if not settings.is_ai_detection_active:
            logger.info(
                "API-only mode active (AI_DETECTION_ENABLED=%s, DETECTOR_PIPELINE_MODE=%s); "
                "skipping Stage 1 / Stage 2 vision model preload.",
                settings.ai_detection_enabled,
                settings.detector_pipeline_mode,
            )
        else:
            try:
                yolo_animal_detector.load_model()
                logger.info("Preloaded Stage 1 wildlife detection weights on startup.")
                if yolo_animal_detector.enable_stage2:
                    try:
                        yolo_animal_detector._classifier.load_model()  # type: ignore[attr-defined]
                        logger.info("Preloaded Stage 2 species classifier on startup.")
                    except Exception as cls_exc:
                        logger.warning("Stage 2 classifier preload skipped/unavailable: %s", cls_exc)
            except YoloModelUnavailableError as exc:
                logger.warning("YOLO preload skipped/unavailable: %s", exc)
    yield


def create_app(enable_lifespan: bool = True) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    validate_production_database_url(
        settings.database_url,
        is_production=settings.is_production,
        allow_sqlite=settings.allow_sqlite_in_production,
    )
    allowed_origins = validate_cors_origins(
        settings.cors_origins, is_production=settings.is_production
    )
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="WILDLINK AI — Wildlife Road-Collision Prediction and Prevention API",
        lifespan=lifespan if enable_lifespan else None,
    )

    @application.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    # Register CORSMiddleware after HTTP middlewares so it executes outermost on all responses/preflights.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @application.exception_handler(SQLAlchemyError)
    async def handle_database_error(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.exception("Database error encountered: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "A database error occurred while processing the request."},
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected internal server error occurred."},
        )

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    def health_check(db: Session = Depends(get_db)) -> HealthResponse:
        """Verify API availability, database connectivity, and AI/storage readiness."""
        db.execute(text("SELECT 1"))
        return HealthResponse(
            status="ok",
            app_name=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
            database="connected",
            storage_backend=settings.storage_backend,
            risk_model_loaded=risk_model_service.is_loaded,
            yolo_model_loaded=yolo_animal_detector.is_loaded,
            ai_detection_enabled=settings.is_ai_detection_active,
            detector_pipeline_mode=settings.detector_pipeline_mode,
            timestamp=datetime.now(timezone.utc),
        )

    application.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
