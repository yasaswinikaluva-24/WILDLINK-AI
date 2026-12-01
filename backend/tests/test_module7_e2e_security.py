"""Module 7 Full-System E2E Integration, Security Audit, and Reliability Tests."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from app.ai.detector import (
    DETECTION_LIMITATIONS,
    SUPPORTED_YOLO_ANIMAL_CLASSES,
    DetectedAnimalObject,
    YoloAnimalDetector,
    YoloInferenceOutput,
    YoloModelUnavailableError,
)
from app.config import settings
from app.database import Base, create_db_engine, get_db
from app.main import create_app
from app.models import RoadSegment
from app.seed import seed_sample_data


def _jpeg_bytes(size: tuple[int, int] = (200, 150)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color=(30, 100, 45)).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture()
def e2e_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    """Isolated end-to-end client across Modules 1–6."""
    db_file = tmp_path / "e2e_wildlink.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )

    import app.models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_sample_data(db)

    from app.ai import risk_model as risk_model_module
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
    monkeypatch.setattr(
        image_storage, "settings", replace(settings, upload_dir=upload_dir)
    )

    test_app = create_app(enable_lifespan=False)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    with TestClient(test_app) as client:
        client.upload_dir = upload_dir  # type: ignore[attr-defined]
        client.session_factory = TestingSessionLocal  # type: ignore[attr-defined]
        yield client

    test_engine.dispose()


def test_full_end_to_end_system_workflow(
    e2e_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercises Health -> Cameras/Segments -> Detection -> Incident/Review -> Analytics -> Prevention."""
    # 1. Health & security headers
    health = e2e_client.get("/health")
    assert health.status_code == 200
    assert health.json()["database"] == "connected"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"

    # 2. Cameras & road segments
    assert len(e2e_client.get("/api/v1/cameras").json()) == 5
    assert len(e2e_client.get("/api/v1/road-segments").json()) == 4

    # 3. Real multi-stage inference if local weights exist, plus integrated multi-animal verification
    artifacts_dir = Path(__file__).resolve().parent.parent / "artifacts"
    if any((artifacts_dir / name).exists() for name in ("MDV6-yolov10-c.pt", "yolov8n.pt")):
        real_upload = e2e_client.post(
            "/api/v1/detections/upload",
            files={"file": ("trail.jpg", _jpeg_bytes(), "image/jpeg")},
            data={"camera_id": "1", "confidence_threshold": "0.35"},
        )
        assert real_upload.status_code == 200
        upload_payload = real_upload.json()
        assert upload_payload["model_name"] in {
            "yolov8n.pt",
            "MDV6-yolov10-c.pt",
            "yoloe-11s-seg.pt",
            "google/speciesnet-v4.0.2a-always-crop",
            "hf-hub:imageomics/bioclip",
        }
        assert upload_payload["stage1_model_name"] in {
            "MDV6-yolov10-c.pt",
            "yoloe-11s-seg.pt",
            "yolov8n.pt",
        }

    # Simulated positive multi-animal detection through the real detection service
    from app.services import detection_service

    class _PositiveDetector:
        def detect_image(self, image_path: Path, *, confidence_threshold: float | None = None):
            assert image_path.exists()
            return YoloInferenceOutput(
                detections=[
                    DetectedAnimalObject(
                        "elephant", "elephant", 0.93, [20.0, 30.0, 140.0, 130.0], True
                    )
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
            db, detector=_PositiveDetector(), **kwargs
        ),
    )

    upload_resp = e2e_client.post(
        "/api/v1/detections/upload",
        files={"file": ("elephant_sighting.jpg", _jpeg_bytes(), "image/jpeg")},
        data={
            "camera_id": "1",
            "weather_condition": "fog",
            "time_of_day": "dusk",
            "visibility_meters": "70",
            "traffic_volume_level": "high",
        },
    )
    assert upload_resp.status_code == 200
    up_data = upload_resp.json()
    assert up_data["total_animals_detected"] == 1
    assert up_data["risk_assessment"]["risk_category"] in {"High", "Critical"}
    assert up_data["generated_alert"]["is_verified_collision_incident"] is False

    # 4. Incident submission -> duplicate flagging -> verification -> risk update
    t0 = datetime(2026, 11, 29, 19, 0, tzinfo=timezone.utc)
    inc1 = e2e_client.post(
        "/api/v1/incidents",
        json={
            "species": "elephant",
            "incident_at": t0.isoformat(),
            "latitude": 11.5901,
            "longitude": 76.5492,
            "road_segment_id": 1,
            "incident_type": "confirmed_collision",
            "animal_count": 1,
            "reporter_role": "ranger",
        },
    )
    assert inc1.status_code == 201
    inc1_id = inc1.json()["incident"]["id"]

    inc2_dup = e2e_client.post(
        "/api/v1/incidents",
        json={
            "species": "elephant",
            "incident_at": (t0 + timedelta(minutes=25)).isoformat(),
            "latitude": 11.5905,
            "longitude": 76.5494,
            "road_segment_id": 1,
            "incident_type": "unverified_community_report",
            "animal_count": 1,
            "reporter_role": "community",
        },
    )
    assert inc2_dup.status_code == 201
    assert inc2_dup.json()["incident"]["is_flagged_duplicate"] is True

    rev = e2e_client.post(
        f"/api/v1/incidents/{inc1_id}/review",
        json={"status": "verified", "reviewed_by": "RangerLead"},
    )
    assert rev.status_code == 200
    assert rev.json()["incident"]["status"] == "verified"
    assert rev.json()["risk_update"] is not None

    # 5. Analytics endpoints reflect verified vs pending separation
    summary = e2e_client.get("/api/v1/analytics/summary").json()
    assert summary["total_incidents"] == 2
    assert summary["status_breakdown"]["verified"] == 1
    assert summary["status_breakdown"]["submitted"] == 1
    assert summary["flagged_duplicates"] == 1

    # 6. Prevention analysis -> rerun deduplication -> status update -> summary
    p1 = e2e_client.post("/api/v1/prevention/analyze/1")
    assert p1.status_code == 200
    assert p1.json()["evidence_summary"]["verified_real_collisions"] == 1
    assert p1.json()["created_count"] >= 3

    p2 = e2e_client.post("/api/v1/prevention/analyze/1")
    assert p2.status_code == 200
    assert p2.json()["created_count"] == 0
    assert p2.json()["updated_count"] == len(p1.json()["recommendations"])

    rec_id = p1.json()["recommendations"][0]["id"]
    upd = e2e_client.patch(
        f"/api/v1/prevention/recommendations/{rec_id}/status",
        json={"status": "approved", "reviewed_by": "SafetyLead"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "approved"

    p_sum = e2e_client.get("/api/v1/prevention/summary").json()
    assert p_sum["status_breakdown"]["approved"] == 1
    assert len(e2e_client.get("/api/v1/risk/road-segments").json()) == 4


def test_security_audit_uploads_sql_injection_and_path_disclosure(
    e2e_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies upload sanitization, orphan cleanup on 503, no path leakage, and SQLi safety."""
    # 1. Path traversal & null-byte filenames never escape upload_dir or appear in API responses
    from app.services import detection_service

    class _NoAnimalDetector:
        def detect_image(self, image_path: Path, *, confidence_threshold: float | None = None):
            assert image_path.parent == e2e_client.upload_dir.resolve()  # type: ignore[attr-defined]
            return YoloInferenceOutput(
                detections=[],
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
            db, detector=_NoAnimalDetector(), **kwargs
        ),
    )

    trav = e2e_client.post(
        "/api/v1/detections/upload",
        files={
            "file": (
                "../../Windows/System32/evil\x00.jpg",
                _jpeg_bytes(),
                "image/jpeg",
            )
        },
    )
    assert trav.status_code == 200
    assert "System32" not in trav.json()["image_filename"]
    assert "\\" not in trav.json()["image_filename"]

    # 2. Disguised script payload inside .jpg is rejected with 400
    script_payload = e2e_client.post(
        "/api/v1/detections/upload",
        files={"file": ("xss.jpg", b"<script>alert(1)</script>", "image/jpeg")},
    )
    assert script_payload.status_code == 400

    # 3. Missing YOLO weights cleans up uploaded temp file and avoids leaking full server paths
    before_files = set(e2e_client.upload_dir.iterdir())  # type: ignore[attr-defined]
    failing_detector = YoloAnimalDetector(
        model_path="C:/secret/internal/server/path/missing_weights.pt",
        auto_download=False,
    )
    monkeypatch.setattr(
        "app.api.v1.detections.process_image_detection_upload",
        lambda db, **kwargs: detection_service.process_image_detection_upload(
            db, detector=failing_detector, **kwargs
        ),
    )
    fail_resp = e2e_client.post(
        "/api/v1/detections/upload",
        files={"file": ("cam.jpg", _jpeg_bytes(), "image/jpeg")},
    )
    assert fail_resp.status_code == 503
    assert "C:/secret/internal" not in fail_resp.json()["detail"]
    after_files = set(e2e_client.upload_dir.iterdir())  # type: ignore[attr-defined]
    assert after_files == before_files  # No orphan upload left on disk

    # 4. SQL injection payloads in search/filter queries remain parameterized & harmless
    sqli_incidents = e2e_client.get(
        "/api/v1/incidents", params={"species": "elephant' OR '1'='1'; DROP TABLE road_segments;--"}
    )
    assert sqli_incidents.status_code == 200
    sqli_segments = e2e_client.get(
        "/api/v1/road-segments", params={"corridor_name": "' OR 1=1 --"}
    )
    assert sqli_segments.status_code == 200
    assert sqli_segments.json() == []
    with e2e_client.session_factory() as db:  # type: ignore[attr-defined]
        assert db.query(RoadSegment).count() == 4

    # 5. Nulling non-nullable fields via PATCH returns 422 instead of 500 IntegrityError
    created = e2e_client.post(
        "/api/v1/incidents",
        json={
            "species": "deer",
            "incident_at": datetime.now(timezone.utc).isoformat(),
            "latitude": 11.59,
            "longitude": 76.55,
            "incident_type": "wildlife_sighting",
        },
    ).json()["incident"]
    bad_patch = e2e_client.patch(
        f"/api/v1/incidents/{created['id']}",
        json={"latitude": None},
    )
    assert bad_patch.status_code == 422
