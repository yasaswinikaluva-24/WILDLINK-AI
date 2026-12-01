"""SQLAlchemy ORM models for WILDLINK AI."""

from app.models.alert import Alert
from app.models.camera import Camera
from app.models.data_source import DatasetImportRecord, DatasetSourceRegistry
from app.models.detection import Detection
from app.models.geography import GeographicRegion
from app.models.incident import WildlifeIncident
from app.models.prevention import PreventionRecommendation
from app.models.risk_prediction import RiskPrediction
from app.models.road_segment import RoadSegment

__all__ = [
    "Alert",
    "Camera",
    "DatasetImportRecord",
    "DatasetSourceRegistry",
    "Detection",
    "GeographicRegion",
    "PreventionRecommendation",
    "RiskPrediction",
    "RoadSegment",
    "WildlifeIncident",
]

__all__ = [
    "RoadSegment",
    "Camera",
    "Detection",
    "RiskPrediction",
    "Alert",
    "WildlifeIncident",
    "PreventionRecommendation",
]
