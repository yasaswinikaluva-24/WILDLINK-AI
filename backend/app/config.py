"""Application configuration for WILDLINK AI backend."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


DEFAULT_CORS_ORIGINS = ",".join(
    (
        "https://wildlink-ai-frontend.vercel.app",
        "https://wildlink-ai-frontend-1eyiw9k5n-yasaswini-kaluva.vercel.app",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    )
)


def parse_cors_origins(raw_origins: str) -> list[str]:
    """Parse comma-separated CORS origins cleanly while stripping quotes and trailing slashes."""
    cleaned: list[str] = []
    for origin in raw_origins.split(","):
        normalized = origin.strip().strip("\"'").rstrip("/")
        if normalized and normalized not in cleaned:
            cleaned.append(normalized)
    return cleaned


@dataclass(frozen=True)
class Settings:
    """Centralized application settings loaded from environment variables."""

    environment: str = os.getenv("ENVIRONMENT", "development").strip().lower()
    app_name: str = os.getenv("APP_NAME", "WILDLINK AI API")
    app_version: str = os.getenv("APP_VERSION", "0.1.0")
    api_v1_prefix: str = os.getenv("API_V1_PREFIX", "/api/v1")
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(BASE_DIR / 'data' / 'wildlink.db').as_posix()}",
    )
    sample_dataset_path: Path = BASE_DIR / "data" / "sample_dataset.json"
    natural_earth_countries_path: Path = BASE_DIR / "data" / "ne_110m_admin_0_countries.geojson"
    synthetic_risk_dataset_path: Path = BASE_DIR / "data" / "synthetic_risk_dataset.csv"
    artifacts_dir: Path = BASE_DIR / "artifacts"
    model_storage_dir: Path = Path(
        os.getenv("MODEL_STORAGE_DIR", str(BASE_DIR / "artifacts"))
    )
    upload_dir: Path = BASE_DIR / "data" / "uploads"
    storage_backend: str = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    s3_bucket_name: str = os.getenv("S3_BUCKET_NAME", "").strip()
    s3_endpoint_url: str = os.getenv("S3_ENDPOINT_URL", "").strip()
    s3_region: str = os.getenv("S3_REGION", "auto").strip()
    s3_access_key_id: str = os.getenv("S3_ACCESS_KEY_ID", "").strip()
    s3_secret_access_key: str = os.getenv("S3_SECRET_ACCESS_KEY", "").strip()
    s3_key_prefix: str = os.getenv("S3_KEY_PREFIX", "uploads").strip().strip("/")
    risk_model_path: Path = BASE_DIR / "artifacts" / "risk_model.joblib"
    risk_model_metadata_path: Path = BASE_DIR / "artifacts" / "risk_model_metadata.json"
    yolo_model_path: str = os.getenv(
        "YOLO_MODEL_PATH",
        str(Path(os.getenv("MODEL_STORAGE_DIR", str(BASE_DIR / "artifacts"))) / "yolov8n.pt"),
    )
    yolo_confidence_threshold: float = float(
        os.getenv("YOLO_CONFIDENCE_THRESHOLD", "0.35")
    )
    yolo_iou_threshold: float = float(os.getenv("YOLO_IOU_THRESHOLD", "0.45"))
    yolo_auto_download: bool = (
        os.getenv("YOLO_AUTO_DOWNLOAD", "false").lower() == "true"
    )
    yolo_preload_on_startup: bool = (
        os.getenv("YOLO_PRELOAD_ON_STARTUP", "false").lower() == "true"
    )
    ai_detection_enabled: bool = (
        os.getenv("AI_DETECTION_ENABLED", "true").lower() == "true"
    )
    detector_pipeline_mode: str = os.getenv(
        "DETECTOR_PIPELINE_MODE", "multistage"
    ).strip().lower()
    localizer_backend: str = os.getenv("LOCALIZER_BACKEND", "megadetector").strip().lower()
    megadetector_model_path: str = os.getenv(
        "MEGADETECTOR_MODEL_PATH",
        str(Path(os.getenv("MODEL_STORAGE_DIR", str(BASE_DIR / "artifacts"))) / "MDV6-yolov10-c.pt"),
    )
    yoloe_model_path: str = os.getenv(
        "YOLOE_MODEL_PATH",
        str(Path(os.getenv("MODEL_STORAGE_DIR", str(BASE_DIR / "artifacts"))) / "yoloe-11s-seg.pt"),
    )
    species_classifier_backend: str = os.getenv(
        "SPECIES_CLASSIFIER_BACKEND", "speciesnet"
    ).strip().lower()
    speciesnet_dir: Path = Path(
        os.getenv(
            "SPECIESNET_DIR",
            str(Path(os.getenv("MODEL_STORAGE_DIR", str(BASE_DIR / "artifacts"))) / "speciesnet"),
        )
    )
    speciesnet_model_filename: str = os.getenv(
        "SPECIESNET_MODEL_FILENAME",
        "always_crop_99710272_22x8_v12_epoch_00148.pt",
    )
    speciesnet_labels_filename: str = os.getenv(
        "SPECIESNET_LABELS_FILENAME",
        "always_crop_99710272_22x8_v12_epoch_00148.labels.20251208.txt",
    )
    species_classifier_model: str = os.getenv(
        "SPECIES_CLASSIFIER_MODEL", "hf-hub:imageomics/bioclip"
    ).strip()
    detect_animal_faces: bool = (
        os.getenv("DETECT_ANIMAL_FACES", "true").lower() == "true"
    )
    min_species_confidence: float = float(os.getenv("MIN_SPECIES_CONFIDENCE", "0.35"))
    max_upload_size_bytes: int = int(
        os.getenv("MAX_UPLOAD_SIZE_BYTES", str(10 * 1024 * 1024))
    )
    allowed_image_extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp")
    allowed_image_mime_types: tuple[str, ...] = (
        "image/jpeg",
        "image/png",
        "image/webp",
    )
    alert_risk_threshold: float = float(os.getenv("ALERT_RISK_THRESHOLD", "0.65"))
    alert_min_confidence: float = float(os.getenv("ALERT_MIN_CONFIDENCE", "0.50"))
    incident_duplicate_distance_meters: float = float(
        os.getenv("INCIDENT_DUPLICATE_DISTANCE_METERS", "500.0")
    )
    incident_duplicate_time_window_minutes: int = int(
        os.getenv("INCIDENT_DUPLICATE_TIME_WINDOW_MINUTES", "120")
    )
    hotspot_cluster_radius_meters: float = float(
        os.getenv("HOTSPOT_CLUSTER_RADIUS_METERS", "1000.0")
    )
    seed_sample_data_on_startup: bool = (
        os.getenv(
            "SEED_SAMPLE_DATA_ON_STARTUP",
            "false" if os.getenv("ENVIRONMENT", "development").strip().lower() == "production" else "true",
        ).lower()
        == "true"
    )
    auto_train_risk_model_on_startup: bool = (
        os.getenv("AUTO_TRAIN_RISK_MODEL_ON_STARTUP", "true").lower() == "true"
    )
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    cors_origins: list[str] = field(
        default_factory=lambda: parse_cors_origins(
            os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
        )
    )

    allow_sqlite_in_production: bool = (
        os.getenv("ALLOW_SQLITE_IN_PRODUCTION", "false").lower() == "true"
    )

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_ai_detection_active(self) -> bool:
        return self.ai_detection_enabled and self.detector_pipeline_mode != "api_only"


def validate_cors_origins(
    origins: list[str], *, is_production: bool, allow_credentials: bool = True
) -> list[str]:
    """Reject empty production lists and wildcard '*' origins when credentials are enabled."""
    if any(origin == "*" for origin in origins) and (is_production or allow_credentials):
        raise ValueError(
            "CORS_ORIGINS must list explicit origin URLs (no '*') when ENVIRONMENT=production or credentials are enabled."
        )
    if is_production and not origins:
        raise ValueError(
            "CORS_ORIGINS must list explicit origin URLs (no '*') when ENVIRONMENT=production."
        )
    return origins


settings = Settings()
