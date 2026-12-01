"""Module 8 production readiness tests: Postgres URL normalization, S3 adapter, CORS & configs."""

from __future__ import annotations

import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from app.ai.detector import (
    DETECTION_LIMITATIONS,
    SUPPORTED_YOLO_ANIMAL_CLASSES,
    DetectedAnimalObject,
    YoloInferenceOutput,
)
from app.config import settings, validate_cors_origins
from app.database import Base, create_db_engine, get_db, normalize_database_url
from app.main import create_app
from app.models import Detection
from app.seed import seed_sample_data


def _jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (180, 120), color=(25, 110, 40)).save(buf, format="JPEG")
    return buf.getvalue()


def test_postgres_url_normalization_and_production_cors_guard() -> None:
    """PostgreSQL URLs normalize to psycopg v3 and production forbids wildcard CORS."""
    assert (
        normalize_database_url("postgres://user:pass@db.example.com:5432/wildlink")
        == "postgresql+psycopg://user:pass@db.example.com:5432/wildlink"
    )
    assert (
        normalize_database_url("postgresql://user:pass@db.example.com:5432/wildlink")
        == "postgresql+psycopg://user:pass@db.example.com:5432/wildlink"
    )
    assert normalize_database_url("sqlite:///./data/wildlink.db") == "sqlite:///./data/wildlink.db"

    assert validate_cors_origins(["https://wildlink.vercel.app"], is_production=True) == [
        "https://wildlink.vercel.app"
    ]
    with pytest.raises(ValueError, match="no '\\*'"):
        validate_cors_origins(["*"], is_production=True)
    with pytest.raises(ValueError, match="no '\\*'"):
        validate_cors_origins([], is_production=True)


def test_s3_storage_adapter_uploads_and_cleans_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies S3/R2 storage persistence flow and temp inference file cleanup."""
    from app.services import detection_service, image_storage

    uploaded_calls: list[dict[str, object]] = []

    class _FakeS3Client:
        def put_object(self, **kwargs):
            uploaded_calls.append(kwargs)

    import boto3

    monkeypatch.setattr(boto3, "client", lambda service, **kwargs: _FakeS3Client())
    monkeypatch.setattr(
        image_storage,
        "settings",
        replace(
            settings,
            storage_backend="s3",
            s3_bucket_name="wildlink-bucket",
            s3_endpoint_url="https://account.r2.cloudflarestorage.com",
            s3_access_key_id="test-key",
            s3_secret_access_key="test-secret",
            s3_key_prefix="uploads",
        ),
    )

    db_file = tmp_path / "test_s3.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_sample_data(db)

    from app.ai import risk_model as risk_model_module

    risk_model_module.risk_model_service.load_or_train(
        dataset_path=tmp_path / "synthetic_risk.csv",
        model_path=tmp_path / "artifacts" / "risk_model.joblib",
        metadata_path=tmp_path / "artifacts" / "risk_model_metadata.json",
        allowed_dir=tmp_path / "artifacts",
        auto_train=True,
    )

    seen_temp_paths: list[Path] = []

    class _FakeDetector:
        def detect_image(self, image_path: Path, *, confidence_threshold: float | None = None):
            seen_temp_paths.append(image_path)
            assert image_path.exists()
            return YoloInferenceOutput(
                detections=[
                    DetectedAnimalObject("elephant", "elephant", 0.9, [10, 10, 80, 80], True)
                ],
                ignored_non_animal_classes=[],
                unsupported_classes_seen=[],
                confidence_threshold=confidence_threshold or 0.35,
                model_name="yolov8n.pt",
                model_type="ultralytics_yolo",
                supported_classes=SUPPORTED_YOLO_ANIMAL_CLASSES,
                limitations=DETECTION_LIMITATIONS,
            )

    monkeypatch.setattr(
        "app.api.v1.detections.process_image_detection_upload",
        lambda db, **kwargs: detection_service.process_image_detection_upload(
            db, detector=_FakeDetector(), **kwargs
        ),
    )

    test_app = create_app(enable_lifespan=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    with TestClient(test_app) as client:
        resp = client.post(
            "/api/v1/detections/upload",
            files={"file": ("elephant.jpg", _jpeg_bytes(), "image/jpeg")},
            data={"camera_id": "1"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(uploaded_calls) == 1
        assert uploaded_calls[0]["Bucket"] == "wildlink-bucket"
        assert str(uploaded_calls[0]["Key"]).startswith("uploads/")
        assert len(seen_temp_paths) == 1
        assert not seen_temp_paths[0].exists()  # Temp file cleaned up after YOLO inference

        # Health endpoint exposes storage & model readiness without leaking secrets
        health = client.get("/health")
        assert health.status_code == 200
        h_json = health.json()
        assert "risk_model_loaded" in h_json
        assert "yolo_model_loaded" in h_json

    with TestingSessionLocal() as db:
        det = db.get(Detection, body["stored_detection_ids"][0])
        assert det is not None
        assert det.image_path == str(uploaded_calls[0]["Key"])

    test_engine.dispose()


def test_s3_missing_credentials_fails_with_503(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing S3 credentials under STORAGE_BACKEND=s3 fail explicitly with 503."""
    from app.services import image_storage

    monkeypatch.setattr(
        image_storage,
        "settings",
        replace(
            settings,
            storage_backend="s3",
            s3_bucket_name="",
            s3_access_key_id="",
            s3_secret_access_key="",
        ),
    )

    with pytest.raises(HTTPException) as exc:
        image_storage.validate_and_store_upload(
            _jpeg_bytes(),
            filename="cam.jpg",
            content_type="image/jpeg",
            storage_backend="s3",
        )
    assert exc.value.status_code == 503


def test_deployment_configuration_files_present_and_valid() -> None:
    """Verifies vercel.json, render.yaml, Dockerfile, and .env.example exist and stay valid."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    vercel_path = repo_root / "frontend" / "vercel.json"
    render_path = repo_root / "render.yaml"
    dockerfile_path = repo_root / "backend" / "Dockerfile"
    env_example_path = repo_root / "backend" / ".env.example"

    assert vercel_path.exists()
    vercel_cfg = json.loads(vercel_path.read_text(encoding="utf-8"))
    assert vercel_cfg["rewrites"][0]["destination"] == "/index.html"

    assert render_path.exists()
    assert "healthCheckPath: /health" in render_path.read_text(encoding="utf-8")

    assert dockerfile_path.exists()
    assert "uvicorn app.main:app" in dockerfile_path.read_text(encoding="utf-8")

    assert env_example_path.exists()
    env_text = env_example_path.read_text(encoding="utf-8")
    assert "DATABASE_URL=" in env_text
    assert "STORAGE_BACKEND=" in env_text
    assert "AI_DETECTION_ENABLED=" in env_text
    assert "MODEL_STORAGE_DIR=" in env_text


def test_render_deployment_readiness_db_guard_api_only_and_docker_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies production DB guard, API-only 503 fallback, and Render rootDir Docker context."""
    from app.ai.detector import YoloAnimalDetector, YoloModelUnavailableError
    from app.database import validate_production_database_url
    from app.services import detection_service

    # 1. Production DB guardrail rejects ephemeral SQLite unless explicitly overridden
    with pytest.raises(ValueError, match="PostgreSQL DATABASE_URL"):
        validate_production_database_url(
            "sqlite:///./data/wildlink.db", is_production=True, allow_sqlite=False
        )
    assert (
        validate_production_database_url(
            "postgres://u:p@db.neon.tech:5432/wildlink?sslmode=require",
            is_production=True,
        )
        == "postgresql+psycopg://u:p@db.neon.tech:5432/wildlink?sslmode=require"
    )
    assert (
        validate_production_database_url(
            "sqlite:///./data/wildlink.db", is_production=True, allow_sqlite=True
        )
        == "sqlite:///./data/wildlink.db"
    )

    # 2. API-only mode raises clean unavailable error without loading PyTorch and yields 503 on upload
    api_only_detector = YoloAnimalDetector(ai_enabled=False)
    sample_img = tmp_path / "sample.jpg"
    sample_img.write_bytes(_jpeg_bytes())
    with pytest.raises(YoloModelUnavailableError, match="API-only mode"):
        api_only_detector.detect_image(sample_img)

    db_file = tmp_path / "api_only.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )
    import app.models  # noqa: F401
    from app.ai import risk_model as risk_model_module

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_sample_data(db)

    risk_model_module.risk_model_service.load_or_train(
        dataset_path=tmp_path / "synthetic_risk.csv",
        model_path=tmp_path / "artifacts" / "risk_model.joblib",
        metadata_path=tmp_path / "artifacts" / "risk_model_metadata.json",
        allowed_dir=tmp_path / "artifacts",
        auto_train=True,
    )

    monkeypatch.setattr(
        "app.api.v1.detections.process_image_detection_upload",
        lambda db, **kwargs: detection_service.process_image_detection_upload(
            db, detector=api_only_detector, **kwargs
        ),
    )

    from app import main as main_module

    monkeypatch.setattr(
        main_module,
        "settings",
        replace(
            settings,
            ai_detection_enabled=False,
            detector_pipeline_mode="api_only",
        ),
    )

    test_app = create_app(enable_lifespan=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    with TestClient(test_app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        h_json = health.json()
        assert h_json["ai_detection_enabled"] is False
        assert h_json["detector_pipeline_mode"] == "api_only"
        assert h_json["risk_model_loaded"] is True

        geo = client.get("/api/v1/geography/boundaries")
        assert geo.status_code == 200

        upload_resp = client.post(
            "/api/v1/detections/upload",
            files={"file": ("cam.jpg", _jpeg_bytes(), "image/jpeg")},
        )
        assert upload_resp.status_code == 503
        assert "API-only mode" in upload_resp.json()["detail"]

    test_engine.dispose()

    # 3. Verify every Dockerfile COPY source resolves inside backend/ (Render rootDir: backend)
    repo_root = Path(__file__).resolve().parent.parent.parent
    backend_dir = repo_root / "backend"
    dockerfile_text = (backend_dir / "Dockerfile").read_text(encoding="utf-8")
    dockerignore_text = (backend_dir / ".dockerignore").read_text(encoding="utf-8")
    render_text = (repo_root / "render.yaml").read_text(encoding="utf-8")

    assert "--host 0.0.0.0 --port ${PORT:-8000}" in dockerfile_text
    assert "ne_110m_admin_0_countries.geojson" in dockerfile_text
    assert "risk_model.joblib" in dockerfile_text
    assert "requirements-api.txt" in dockerfile_text
    assert "artifacts/*.pt" in dockerignore_text
    assert "artifacts/speciesnet/" in dockerignore_text
    assert "rootDir: backend" in render_text
    assert "AI_DETECTION_ENABLED" in render_text

    for line in dockerfile_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("COPY "):
            tokens = stripped.split()[1:-1]
            for src in tokens:
                assert (backend_dir / src).exists(), f"Missing Dockerfile COPY source: {src}"


def test_api_only_startup_without_cv2_or_torch_and_full_ai_retention(tmp_path: Path) -> None:
    """Regresses Render API-only startup without cv2/torch while keeping full AI support intact."""
    import os
    import subprocess
    import sys

    backend_dir = Path(__file__).resolve().parent.parent
    import re

    req_api_lines = [
        line.strip().lower()
        for line in (backend_dir / "requirements-api.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    req_api_pkgs = {re.split(r"[><=!~\[\s]", line, maxsplit=1)[0] for line in req_api_lines}
    for heavy_pkg in (
        "opencv-python",
        "opencv-python-headless",
        "torch",
        "torchvision",
        "ultralytics",
        "onnx",
        "onnx2torch",
        "open-clip-torch",
        "timm",
    ):
        assert heavy_pkg not in req_api_pkgs

    # Spawn a fresh interpreter blocking cv2 and AI packages to simulate requirements-api.txt
    isolated_db = tmp_path / "render_api_only.db"
    probe_script = """
import importlib.abc, sys
from io import BytesIO
from pathlib import Path
from PIL import Image

BLOCKED = {"cv2", "torch", "torchvision", "ultralytics", "onnx", "onnx2torch", "open_clip", "timm"}

class _BlockFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname.split(".")[0] in BLOCKED:
            raise ModuleNotFoundError(f"No module named {fullname!r}")
        return None

sys.meta_path.insert(0, _BlockFinder())

from app.main import app
from app.ai.image_quality import analyze_image_quality
from fastapi.testclient import TestClient

buf = BytesIO()
Image.new("RGB", (140, 100), (30, 110, 45)).save(buf, format="JPEG")
img_bytes = buf.getvalue()

# Image quality fallback also works safely even if cv2 is absent
q = analyze_image_quality(pil_image=Image.open(BytesIO(img_bytes)))
assert q.width == 140 and q.height == 100

with TestClient(app) as client:
    h = client.get("/health")
    assert h.status_code == 200
    h_json = h.json()
    assert h_json["status"] == "ok"
    assert h_json["database"] == "connected"
    assert h_json["ai_detection_enabled"] is False
    assert h_json["detector_pipeline_mode"] == "api_only"
    assert h_json["risk_model_loaded"] is True

    geo = client.get("/api/v1/geography/boundaries")
    assert geo.status_code == 200
    assert len(geo.json()["features"]) > 100

    up = client.post(
        "/api/v1/detections/upload",
        files={"file": ("cam.jpg", img_bytes, "image/jpeg")},
    )
    assert up.status_code == 503
    assert "API-only mode" in up.json()["detail"]

assert not any(mod in sys.modules for mod in BLOCKED), (
    f"Blocked heavy modules were imported: {[m for m in BLOCKED if m in sys.modules]}"
)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(backend_dir)
    env["AI_DETECTION_ENABLED"] = "false"
    env["DETECTOR_PIPELINE_MODE"] = "api_only"
    env["YOLO_PRELOAD_ON_STARTUP"] = "true"
    env["YOLO_AUTO_DOWNLOAD"] = "false"
    env["SEED_SAMPLE_DATA_ON_STARTUP"] = "false"
    env["DATABASE_URL"] = f"sqlite:///{isolated_db.as_posix()}"

    proc = subprocess.run(
        [sys.executable, "-c", probe_script],
        env=env,
        cwd=str(backend_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"API-only isolated subprocess failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    # Verify full AI mode retains image processing imports cleanly in the standard runtime
    from app.ai.image_quality import analyze_image_quality

    rgb_img = Image.new("RGB", (160, 120), (45, 130, 50))
    report = analyze_image_quality(pil_image=rgb_img)
    assert report.width == 160
    assert "cv2" in sys.modules


def test_vercel_production_and_local_cors_preflight_and_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies CORS preflight OPTIONS and API requests for both Vercel origins and local dev."""
    from app import main as main_module
    from app.config import DEFAULT_CORS_ORIGINS, parse_cors_origins

    # Parse helper cleanly strips quotes, whitespace, and trailing slashes without wildcards
    parsed = parse_cors_origins(
        ' "https://wildlink-ai-frontend.vercel.app/", https://wildlink-ai-frontend-1eyiw9k5n-yasaswini-kaluva.vercel.app '
    )
    assert parsed == [
        "https://wildlink-ai-frontend.vercel.app",
        "https://wildlink-ai-frontend-1eyiw9k5n-yasaswini-kaluva.vercel.app",
    ]
    with pytest.raises(ValueError, match="no '\\*'"):
        validate_cors_origins(["*"], is_production=False, allow_credentials=True)

    # Confirm default production + local origins include both Vercel URLs & local dev without wildcard
    defaults = parse_cors_origins(DEFAULT_CORS_ORIGINS)
    assert "https://wildlink-ai-frontend.vercel.app" in defaults
    assert "https://wildlink-ai-frontend-1eyiw9k5n-yasaswini-kaluva.vercel.app" in defaults
    assert "http://localhost:5173" in defaults
    assert "http://127.0.0.1:5173" in defaults
    assert "*" not in defaults

    db_file = tmp_path / "cors_prod.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_sample_data(db)

    monkeypatch.setattr(
        main_module,
        "settings",
        replace(
            settings,
            environment="production",
            database_url="postgresql://user:pass@db.example.com:5432/wildlink?sslmode=require",
            cors_origins=defaults,
        ),
    )

    test_app = create_app(enable_lifespan=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    allowed_origins = [
        "https://wildlink-ai-frontend.vercel.app",
        "https://wildlink-ai-frontend-1eyiw9k5n-yasaswini-kaluva.vercel.app",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    with TestClient(test_app) as client:
        for origin in allowed_origins:
            # Preflight OPTIONS across allowed HTTP methods & Content-Type header
            for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                opt = client.options(
                    "/api/v1/cameras",
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": method,
                        "Access-Control-Request-Headers": "Content-Type, Authorization",
                    },
                )
                assert opt.status_code == 200
                assert opt.headers.get("access-control-allow-origin") == origin
                assert opt.headers.get("access-control-allow-credentials") == "true"
                allow_methods = opt.headers.get("access-control-allow-methods", "")
                for expected_method in ("GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"):
                    assert expected_method in allow_methods

            # Actual GET request to /api/v1/cameras & /health
            cam_resp = client.get("/api/v1/cameras", headers={"Origin": origin})
            assert cam_resp.status_code == 200
            assert isinstance(cam_resp.json(), list)
            assert cam_resp.headers.get("access-control-allow-origin") == origin
            assert cam_resp.headers.get("access-control-allow-credentials") == "true"

            health_resp = client.get("/health", headers={"Origin": origin})
            assert health_resp.status_code == 200
            assert health_resp.headers.get("access-control-allow-origin") == origin

            # Actual POST request (risk predict) from production Vercel origin
            post_resp = client.post(
                "/api/v1/risk/predict",
                json={"road_segment_id": 1, "weather_condition": "clear"},
                headers={"Origin": origin},
            )
            assert post_resp.status_code == 200
            assert post_resp.headers.get("access-control-allow-origin") == origin

        # Untrusted third-party origin MUST NOT be allowed
        blocked_opt = client.options(
            "/api/v1/cameras",
            headers={
                "Origin": "https://untrusted.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in blocked_opt.headers
        blocked_get = client.get(
            "/api/v1/cameras", headers={"Origin": "https://untrusted.example.com"}
        )
        assert blocked_get.status_code == 200
        assert "access-control-allow-origin" not in blocked_get.headers

    test_engine.dispose()
