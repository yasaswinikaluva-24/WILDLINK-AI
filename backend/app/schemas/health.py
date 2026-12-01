"""Pydantic schema for the health check endpoint."""

from datetime import datetime

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """API, database, storage, and AI model readiness response."""

    status: str
    app_name: str
    version: str
    environment: str = "development"
    database: str
    storage_backend: str = "local"
    risk_model_loaded: bool = False
    yolo_model_loaded: bool = False
    ai_detection_enabled: bool = True
    detector_pipeline_mode: str = "multistage"
    timestamp: datetime
