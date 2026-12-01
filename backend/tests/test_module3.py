"""Module 3 verification tests: secure uploads, YOLO detector wrapper, alerts, and APIs."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from app.ai.detector import (
    COCO_ANIMAL_CLASS_MAP,
    DETECTION_LIMITATIONS,
    SUPPORTED_YOLO_ANIMAL_CLASSES,
    DetectedAnimalObject,
    YoloAnimalDetector,
    YoloInferenceOutput,
    YoloModelUnavailableError,
    _map_detected_class,
)
from app.database import Base, create_db_engine, get_db
from app.main import create_app
from app.models import Alert, Detection, RiskPrediction
from app.seed import seed_sample_data
from app.services.image_storage import validate_and_store_upload


def _make_image_bytes(fmt: str = "JPEG", size: tuple[int, int] = (120, 90)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", size, color=(34, 139, 34))
    img.save(buf, format=fmt)
    return buf.getvalue()


class _FakeDetector:
    """Deterministic test double implementing BaseAnimalDetector."""

    def __init__(self, output: YoloInferenceOutput | Exception) -> None:
        self._output = output

    def detect_image(
        self,
        image_path: Path,
        *,
        confidence_threshold: float | None = None,
    ) -> YoloInferenceOutput:
        assert image_path.exists()
        if isinstance(self._output, Exception):
            raise self._output
        if confidence_threshold is None:
            return self._output
        filtered = [
            obj for obj in self._output.detections if obj.confidence >= confidence_threshold
        ]
        return YoloInferenceOutput(
            detections=filtered,
            ignored_non_animal_classes=self._output.ignored_non_animal_classes,
            unsupported_classes_seen=self._output.unsupported_classes_seen,
            confidence_threshold=confidence_threshold,
            model_name=self._output.model_name,
            model_type=self._output.model_type,
            supported_classes=self._output.supported_classes,
            limitations=self._output.limitations,
        )


def test_image_validation_and_security(tmp_path: Path) -> None:
    """Validates image formats, prevents path traversal, and rejects bad/corrupted files."""
    jpeg_bytes = _make_image_bytes("JPEG")
    saved = validate_and_store_upload(
        jpeg_bytes,
        filename="../../etc/passwd/../../trail_cam.jpg",
        content_type="image/jpeg",
        upload_dir=tmp_path,
    )
    assert saved.absolute_path.parent == tmp_path.resolve()
    assert "/" not in saved.storage_filename and "\\" not in saved.storage_filename
    assert saved.storage_filename.endswith(".jpg")
    assert saved.width == 120 and saved.height == 90

    with pytest.raises(Exception) as exc_corrupt:
        validate_and_store_upload(
            b"not-a-real-image-payload",
            filename="corrupt.jpg",
            content_type="image/jpeg",
            upload_dir=tmp_path,
        )
    assert exc_corrupt.value.status_code == 400

    with pytest.raises(Exception) as exc_mismatch:
        validate_and_store_upload(
            jpeg_bytes,
            filename="fake.png",
            content_type="image/png",
            upload_dir=tmp_path,
        )
    assert exc_mismatch.value.status_code == 400

    with pytest.raises(Exception) as exc_ext:
        validate_and_store_upload(
            jpeg_bytes,
            filename="payload.exe",
            content_type="image/jpeg",
            upload_dir=tmp_path,
        )
    assert exc_ext.value.status_code == 415


def test_yolo_class_mapping_and_missing_weights_error(tmp_path: Path) -> None:
    """Class mapping never invents wildlife labels and missing weights fail explicitly."""
    assert _map_detected_class("elephant") == ("elephant", True, False)
    assert _map_detected_class("cow") == ("cattle", True, False)
    assert _map_detected_class("car") == (None, False, True)
    assert _map_detected_class("unknown_species_x") == (None, False, False)
    assert set(SUPPORTED_YOLO_ANIMAL_CLASSES) == set(COCO_ANIMAL_CLASS_MAP.keys())

    detector = YoloAnimalDetector(
        model_path=str(tmp_path / "missing_yolov8n.pt"),
        auto_download=False,
    )
    img_path = tmp_path / "sample.jpg"
    img_path.write_bytes(_make_image_bytes("JPEG"))

    with pytest.raises(YoloModelUnavailableError, match="YOLO weights file not found"):
        detector.detect_image(img_path)


@pytest.fixture()
def detection_api_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    """Isolated TestClient wired to temp SQLite DB, temp upload dir, and Module 2 risk model."""
    db_file = tmp_path / "test_module3.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )

    import app.models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_sample_data(db)

    from app.ai import risk_model as risk_model_module
    from app.config import settings
    from app.services import image_storage

    risk_model_module.risk_model_service.load_or_train(
        dataset_path=tmp_path / "synthetic_risk.csv",
        model_path=tmp_path / "artifacts" / "risk_model.joblib",
        metadata_path=tmp_path / "artifacts" / "risk_model_metadata.json",
        allowed_dir=tmp_path / "artifacts",
        auto_train=True,
    )

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    patched_settings = replace(settings, upload_dir=upload_dir)
    monkeypatch.setattr(image_storage, "settings", patched_settings)

    test_app = create_app(enable_lifespan=False)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    with TestClient(test_app) as client:
        client.session_factory = TestingSessionLocal  # type: ignore[attr-defined]
        client.upload_dir = upload_dir  # type: ignore[attr-defined]
        yield client

    test_engine.dispose()


def test_upload_multiple_animals_persists_detection_risk_and_alert(
    detection_api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multi-animal upload persists Detection rows, RiskPrediction, and automated Alert."""
    fake_output = YoloInferenceOutput(
        detections=[
            DetectedAnimalObject("elephant", "elephant", 0.91, [10.0, 20.0, 80.0, 70.0], True),
            DetectedAnimalObject("elephant", "elephant", 0.84, [82.0, 22.0, 115.0, 75.0], True),
            DetectedAnimalObject("cow", "cattle", 0.77, [5.0, 40.0, 45.0, 85.0], True),
        ],
        ignored_non_animal_classes=["car"],
        unsupported_classes_seen=[],
        confidence_threshold=0.35,
        model_name="yolov8n.pt",
        model_type="ultralytics_yolo",
        supported_classes=SUPPORTED_YOLO_ANIMAL_CLASSES,
        limitations=DETECTION_LIMITATIONS,
    )
    from app.services import detection_service

    monkeypatch.setattr(
        detection_service, "yolo_animal_detector", _FakeDetector(fake_output)
    )
    # Also ensure default arg binding uses patched detector
    monkeypatch.setattr(
        "app.api.v1.detections.process_image_detection_upload",
        lambda db, **kwargs: detection_service.process_image_detection_upload(
            db, detector=_FakeDetector(fake_output), **kwargs
        ),
    )

    resp = detection_api_client.post(
        "/api/v1/detections/upload",
        files={"file": ("../hack/crossing.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
        data={
            "camera_id": "1",
            "weather_condition": "fog",
            "time_of_day": "dusk",
            "visibility_meters": "60",
            "traffic_volume_level": "high",
            "notes": "Test multi-animal upload",
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["total_animals_detected"] == 3
    assert len(payload["detected_objects"]) == 3
    assert len(payload["stored_detection_ids"]) == 2  # elephant (2) + cattle (1)
    assert payload["road_segment_id"] == 1
    assert payload["ignored_non_animal_classes"] == ["car"]
    assert "/" not in payload["image_filename"] and "\\" not in payload["image_filename"]
    assert payload["risk_assessment"] is not None
    assert payload["risk_assessment"]["prediction_id"] is not None
    assert payload["generated_alert"] is not None
    assert payload["generated_alert"]["is_verified_collision_incident"] is False
    assert "NOT a verified collision incident" in payload["generated_alert"]["message"]

    with detection_api_client.session_factory() as db:  # type: ignore[attr-defined]
        assert db.query(Detection).filter(Detection.source_type == "image_upload").count() == 3
        alert = db.get(Alert, payload["generated_alert"]["alert_id"])
        assert alert is not None
        assert alert.data_source == "yolo_automated_detection_alert"
        pred = db.get(RiskPrediction, payload["risk_assessment"]["prediction_id"])
        assert pred is not None


def test_upload_zero_detections_and_low_risk_no_alert(
    detection_api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Handles 0 detections honestly and suppresses alerts when thresholds are not met."""
    empty_output = YoloInferenceOutput(
        detections=[],
        ignored_non_animal_classes=["truck"],
        unsupported_classes_seen=["unmapped_creature"],
        confidence_threshold=0.50,
        model_name="yolov8n.pt",
        model_type="ultralytics_yolo",
        supported_classes=SUPPORTED_YOLO_ANIMAL_CLASSES,
        limitations=DETECTION_LIMITATIONS,
    )
    from app.services import detection_service

    monkeypatch.setattr(
        "app.api.v1.detections.process_image_detection_upload",
        lambda db, **kwargs: detection_service.process_image_detection_upload(
            db, detector=_FakeDetector(empty_output), **kwargs
        ),
    )

    resp = detection_api_client.post(
        "/api/v1/detections/upload",
        files={"file": ("empty.png", _make_image_bytes("PNG"), "image/png")},
        data={"road_segment_id": "4", "confidence_threshold": "0.50"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_animals_detected"] == 0
    assert data["stored_detection_ids"] == []
    assert data["risk_assessment"] is None
    assert data["generated_alert"] is None
    assert data["unsupported_classes_seen"] == ["unmapped_creature"]


def test_upload_rejects_oversized_invalid_and_missing_model(
    detection_api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enforces upload size cap, file validation, camera/segment consistency, and 503 on missing YOLO."""
    from app.services import detection_service, image_storage

    # Corrupted JPEG payload -> 400
    corrupt_resp = detection_api_client.post(
        "/api/v1/detections/upload",
        files={"file": ("bad.jpg", b"not-a-valid-image", "image/jpeg")},
    )
    assert corrupt_resp.status_code == 400

    # Oversized upload -> 413
    small_cap_settings = replace(
        image_storage.settings, max_upload_size_bytes=100
    )
    monkeypatch.setattr(image_storage, "settings", small_cap_settings)
    big_resp = detection_api_client.post(
        "/api/v1/detections/upload",
        files={"file": ("big.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
    )
    assert big_resp.status_code == 413
    normal_cap_settings = replace(
        image_storage.settings, max_upload_size_bytes=10 * 1024 * 1024
    )
    monkeypatch.setattr(image_storage, "settings", normal_cap_settings)

    # Camera/segment mismatch -> 422
    mismatch = detection_api_client.post(
        "/api/v1/detections/upload",
        files={"file": ("ok.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
        data={"camera_id": "1", "road_segment_id": "4"},
    )
    assert mismatch.status_code == 422

    # Missing YOLO weights -> 503 with setup instructions
    monkeypatch.setattr(
        "app.api.v1.detections.process_image_detection_upload",
        lambda db, **kwargs: detection_service.process_image_detection_upload(
            db,
            detector=_FakeDetector(
                YoloModelUnavailableError("YOLO weights file not found at missing.pt")
            ),
            **kwargs,
        ),
    )
    unavail = detection_api_client.post(
        "/api/v1/detections/upload",
        files={"file": ("ok.jpg", _make_image_bytes("JPEG"), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert unavail.status_code == 503
    assert "YOLO weights file not found" in unavail.json()["detail"]


def test_get_detection_history_filters_and_hides_server_paths(
    detection_api_client: TestClient,
) -> None:
    """GET /api/v1/detections returns paginated records without exposing server filesystem paths."""
    resp = detection_api_client.get("/api/v1/detections")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2
    assert all(item["is_synthetic"] is True for item in body["items"])

    filtered = detection_api_client.get(
        "/api/v1/detections", params={"species": "elephant", "source_type": "image_upload"}
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["species"] == "elephant"
