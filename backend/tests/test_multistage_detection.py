"""Comprehensive evaluation & safety tests for the Multi-Stage Wildlife Detection pipeline."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.detector import (
    YoloAnimalDetector,
    YoloModelUnavailableError,
    _deduplicate_candidate_boxes,
)
from app.ai.image_quality import analyze_image_quality
from app.ai.species_classifier import (
    UNKNOWN_SPECIES_LABEL,
    SpeciesCandidateScore,
    SpeciesClassificationResult,
    SpeciesClassifierUnavailableError,
)
from app.database import Base, create_db_engine, get_db
from app.main import create_app
from app.models import Alert, Detection, RiskPrediction
from app.seed import ensure_global_reference_data, seed_sample_data


def _photo_like_image(
    *, size: tuple[int, int] = (240, 180), brightness: int = 135, blur_radius: float = 0.0
) -> bytes:
    rng = np.random.default_rng(42)
    base = rng.integers(
        max(0, brightness - 35),
        min(255, brightness + 35),
        size=(size[1], size[0], 3),
        dtype=np.uint8,
    )
    img = Image.fromarray(base, mode="RGB")
    draw = ImageDraw.Draw(img)
    draw.rectangle([30, 30, 140, 150], fill=(brightness, max(0, brightness - 25), 40))
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _flat_illustration_bytes(size: tuple[int, int] = (240, 180)) -> bytes:
    img = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 35, 180, 150], fill=(255, 130, 20), outline=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _empty_uniform_bytes(size: tuple[int, int] = (200, 150)) -> bytes:
    img = Image.new("RGB", size, (118, 122, 120))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _BoxObj:
    def __init__(self, cls_id: int, conf: float, xyxy: list[float]) -> None:
        self.cls = [np.array(cls_id)]
        self.conf = [np.array(conf)]
        self.xyxy = [np.array(xyxy, dtype=float)]


class _PredictResult:
    def __init__(self, boxes: list[_BoxObj]) -> None:
        self.boxes = boxes


class _StubStage1Model:
    def __init__(self, names: dict[int, str], boxes: list[_BoxObj]) -> None:
        self.names = names
        self._boxes = boxes

    def predict(self, **kwargs):
        return [_PredictResult(self._boxes)]


class _StubStage2Classifier:
    model_id = "hf-hub:imageomics/bioclip"

    def __init__(self, results_queue: list[SpeciesClassificationResult], *, is_illustration: bool = False) -> None:
        self._results = list(results_queue)
        self._idx = 0
        self._is_illustration = is_illustration

    def check_image_domain(self, full_image, *, quality):
        return (self._is_illustration or quality.is_illustration_heuristic), (
            0.94 if self._is_illustration else 0.08
        )

    def classify_crop(self, crop_image, *, quality, stage1_hint_label=None, stage1_confidence=None):
        if isinstance(self._results, Exception):
            raise self._results
        item = self._results[min(self._idx, len(self._results) - 1)]
        self._idx += 1
        # Respect image quality uncertainty gates realistically
        if quality.blur_label == "severely_blurry" and item.confidence < 0.55:
            return SpeciesClassificationResult(
                species_code="unknown",
                display_label=UNKNOWN_SPECIES_LABEL,
                scientific_name=None,
                confidence=item.confidence,
                identification_status="unknown_insufficient_evidence",
                top_candidates=item.top_candidates,
                is_illustration=False,
                illustration_confidence=0.05,
                uncertainty_reason="Severe motion blur prevents reliable species identification.",
                model_name=self.model_id,
                model_version="bioclip_vit_b16_v1",
            )
        return item


def _make_species_res(
    code: str,
    name: str,
    sci: str | None,
    conf: float,
    *,
    status: str = "identified",
    is_illustration: bool = False,
    uncertainty_reason: str | None = None,
) -> SpeciesClassificationResult:
    display = UNKNOWN_SPECIES_LABEL if code == "unknown" else f"{name} ({sci})"
    return SpeciesClassificationResult(
        species_code=code,
        display_label=display,
        scientific_name=sci,
        confidence=conf,
        identification_status=status,
        top_candidates=[
            SpeciesCandidateScore(code, name, sci or "Unknown", conf),
        ],
        is_illustration=is_illustration,
        illustration_confidence=0.92 if is_illustration else 0.04,
        uncertainty_reason=uncertainty_reason,
        model_name="hf-hub:imageomics/bioclip",
        model_version="bioclip_vit_b16_v1",
    )


def _wire_stubbed_detector(
    monkeypatch: pytest.MonkeyPatch,
    *,
    stage1_names: dict[int, str],
    stage1_boxes: list[_BoxObj],
    stage2_classifier,
    face_boxes: list[_BoxObj] | None = None,
) -> YoloAnimalDetector:
    det = YoloAnimalDetector(
        model_path="yolov8n.pt",
        enable_stage2=True,
        detect_faces=face_boxes is not None,
        classifier=stage2_classifier,
    )
    stub_model = _StubStage1Model(stage1_names, stage1_boxes)
    stub_face = _StubStage1Model({0: "animal face"}, face_boxes or [])
    det._model = stub_model
    det._face_model = stub_face if face_boxes is not None else None
    det._active_localizer_type = "yoloe"
    det._active_model_name = "yoloe-11s-seg.pt"
    monkeypatch.setattr(det, "load_model", lambda: stub_model)
    return det


@pytest.fixture()
def multistage_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_multistage.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_sample_data(db)
        ensure_global_reference_data(db)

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
        image_storage,
        "settings",
        replace(image_storage.settings, upload_dir=upload_dir),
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
        client.session_factory = TestingSessionLocal  # type: ignore[attr-defined]
        yield client
    test_engine.dispose()


def _patch_upload_detector(monkeypatch: pytest.MonkeyPatch, det: YoloAnimalDetector) -> None:
    from app.services import detection_service

    monkeypatch.setattr(detection_service, "yolo_animal_detector", det)
    monkeypatch.setattr(
        "app.api.v1.detections.process_image_detection_upload",
        lambda db, **kwargs: detection_service.process_image_detection_upload(
            db, detector=det, **kwargs
        ),
    )


def test_tiger_and_leopard_vs_dog_disambiguation(
    multistage_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even if Stage 1 COCO emits 'dog', Stage 2 identifies Tiger and Leopard accurately."""
    # Tiger vs Dog
    det_tiger = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "dog"},
        stage1_boxes=[_BoxObj(0, 0.88, [20, 25, 190, 160])],
        stage2_classifier=_StubStage2Classifier(
            [_make_species_res("tiger", "Tiger", "Panthera tigris", 0.91)]
        ),
        face_boxes=[_BoxObj(0, 0.82, [45, 20, 95, 75])],
    )
    _patch_upload_detector(monkeypatch, det_tiger)
    resp_tiger = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("tiger.jpg", _photo_like_image(), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert resp_tiger.status_code == 200
    body = resp_tiger.json()
    assert body["total_animals_detected"] == 1
    obj = body["detected_objects"][0]
    assert obj["raw_class_name"] == "dog"
    assert obj["mapped_species"] == "tiger"
    assert "Panthera tigris" in obj["display_species_name"]
    assert obj["identification_status"] == "identified"
    assert obj["face_bbox"] is not None

    # Leopard vs Dog
    det_leopard = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "dog"},
        stage1_boxes=[_BoxObj(0, 0.85, [15, 20, 180, 150])],
        stage2_classifier=_StubStage2Classifier(
            [_make_species_res("leopard", "Leopard", "Panthera pardus", 0.87)]
        ),
    )
    _patch_upload_detector(monkeypatch, det_leopard)
    resp_leopard = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("leopard.jpg", _photo_like_image(), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert resp_leopard.status_code == 200
    assert resp_leopard.json()["detected_objects"][0]["mapped_species"] == "leopard"


def test_deer_elephant_and_multiple_animals_with_dedup(
    multistage_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Overlapping Stage 1 prompts on one animal merge cleanly; multiple distinct animals classify independently."""
    merged = _deduplicate_candidate_boxes(
        [
            {"raw_label": "deer", "confidence": 0.82, "bbox": [10, 10, 100, 100]},
            {"raw_label": "wild animal", "confidence": 0.74, "bbox": [12, 12, 98, 98]},
            {"raw_label": "elephant", "confidence": 0.91, "bbox": [120, 20, 230, 170]},
        ]
    )
    assert len(merged) == 2

    det_multi = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "deer", 1: "wild animal", 2: "elephant"},
        stage1_boxes=[
            _BoxObj(2, 0.91, [120, 20, 230, 170]),
            _BoxObj(0, 0.82, [10, 10, 100, 100]),
            _BoxObj(1, 0.74, [12, 12, 98, 98]),
        ],
        stage2_classifier=_StubStage2Classifier(
            [
                _make_species_res("elephant", "Elephant", "Elephas maximus / Loxodonta africana", 0.95),
                _make_species_res("spotted_deer", "Spotted Deer (Chital)", "Axis axis", 0.86),
            ]
        ),
    )
    _patch_upload_detector(monkeypatch, det_multi)
    resp = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("herd.jpg", _photo_like_image(), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["total_animals_detected"] == 2
    species_list = [o["mapped_species"] for o in payload["detected_objects"]]
    assert species_list == ["elephant", "spotted_deer"]


def test_illustration_detection_prevents_incident_alert_and_db_pollution(
    multistage_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Animal illustrations are flagged cleanly and NEVER persist road wildlife detections or alerts."""
    det_ill = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "tiger"},
        stage1_boxes=[_BoxObj(0, 0.92, [40, 35, 180, 150])],
        stage2_classifier=_StubStage2Classifier(
            [_make_species_res("tiger", "Tiger", "Panthera tigris", 0.89, is_illustration=True)],
            is_illustration=True,
        ),
    )
    _patch_upload_detector(monkeypatch, det_ill)

    with multistage_client.session_factory() as db:  # type: ignore[attr-defined]
        before_det = db.scalar(select(func.count(Detection.id)))
        before_alert = db.scalar(select(func.count(Alert.id)))

    resp = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("tiger_drawing.png", _flat_illustration_bytes(), "image/png")},
        data={"road_segment_id": "1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_illustration_detected"] is True
    assert body["stored_detection_ids"] == []
    assert body["risk_assessment"] is None
    assert body["generated_alert"] is None
    assert "illustration" in body["risk_integration_note"].lower()

    with multistage_client.session_factory() as db:  # type: ignore[attr-defined]
        assert db.scalar(select(func.count(Detection.id))) == before_det
        assert db.scalar(select(func.count(Alert.id))) == before_alert


def test_empty_blurry_low_light_no_animal_and_unsupported_species_safety(
    multistage_client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verifies quality heuristics, empty/no-animal filtering, and unknown abstention."""
    # Quality report checks
    blur_file = tmp_path / "blurry.jpg"
    blur_file.write_bytes(_photo_like_image(blur_radius=7.0))
    q_blur = analyze_image_quality(blur_file)
    assert q_blur.blur_label == "severely_blurry"

    dark_file = tmp_path / "night.jpg"
    dark_file.write_bytes(_photo_like_image(brightness=24))
    q_dark = analyze_image_quality(dark_file)
    assert q_dark.lighting_label == "low_light"

    empty_file = tmp_path / "empty.png"
    empty_file.write_bytes(_empty_uniform_bytes())
    q_empty = analyze_image_quality(empty_file)
    assert q_empty.is_empty_or_uniform is True

    # Blurry crop triggers unknown abstention cleanly
    det_blur = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "wild animal"},
        stage1_boxes=[_BoxObj(0, 0.62, [30, 30, 140, 150])],
        stage2_classifier=_StubStage2Classifier(
            [_make_species_res("deer", "Deer", "Cervidae", 0.44)]
        ),
    )
    _patch_upload_detector(monkeypatch, det_blur)
    resp_blur = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("blurry.jpg", blur_file.read_bytes(), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert resp_blur.status_code == 200
    b_body = resp_blur.json()
    assert b_body["detected_objects"][0]["mapped_species"] == "unknown"
    assert b_body["detected_objects"][0]["display_species_name"] == UNKNOWN_SPECIES_LABEL
    assert b_body["generated_alert"] is None

    # No-animal image (person + car only) -> ignored non-animals, 0 animal detections
    det_no_animal = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "person", 1: "car"},
        stage1_boxes=[_BoxObj(0, 0.90, [10, 10, 60, 150]), _BoxObj(1, 0.92, [80, 60, 220, 160])],
        stage2_classifier=_StubStage2Classifier([]),
    )
    _patch_upload_detector(monkeypatch, det_no_animal)
    resp_car = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("road.jpg", _photo_like_image(), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert resp_car.status_code == 200
    assert resp_car.json()["total_animals_detected"] == 0
    assert set(resp_car.json()["ignored_non_animal_classes"]) == {"person", "car"}

    # Empty image -> 0 detections
    det_empty = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "wild animal"},
        stage1_boxes=[],
        stage2_classifier=_StubStage2Classifier([]),
    )
    _patch_upload_detector(monkeypatch, det_empty)
    resp_empty = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("empty.png", _empty_uniform_bytes(), "image/png")},
    )
    assert resp_empty.status_code == 200
    assert resp_empty.json()["total_animals_detected"] == 0

    # Unsupported / ambiguous unknown species returns UNKNOWN_SPECIES_LABEL
    det_unknown = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "wild animal"},
        stage1_boxes=[_BoxObj(0, 0.70, [30, 30, 140, 150])],
        stage2_classifier=_StubStage2Classifier(
            [
                _make_species_res(
                    "unknown",
                    "Unknown",
                    None,
                    0.22,
                    status="unknown_insufficient_evidence",
                    uncertainty_reason="Insufficient taxonomic probability.",
                )
            ]
        ),
    )
    _patch_upload_detector(monkeypatch, det_unknown)
    resp_unk = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("unk.jpg", _photo_like_image(), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert resp_unk.status_code == 200
    assert resp_unk.json()["detected_objects"][0]["display_species_name"] == UNKNOWN_SPECIES_LABEL
    assert resp_unk.json()["generated_alert"] is None


def test_model_unavailable_and_stage2_failure_safety_gate(
    multistage_client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Missing Stage 1 returns 503; unavailable Stage 2 gates COCO labels to unknown rather than guessing."""
    missing = YoloAnimalDetector(model_path=str(tmp_path / "missing.pt"), auto_download=False)
    img_path = tmp_path / "s.jpg"
    img_path.write_bytes(_photo_like_image())
    with pytest.raises(YoloModelUnavailableError):
        missing.detect_image(img_path)

    class _BrokenClassifier:
        model_id = "hf-hub:imageomics/bioclip"

        def check_image_domain(self, full_image, *, quality):
            raise SpeciesClassifierUnavailableError("BioCLIP weights missing")

        def classify_crop(self, crop_image, *, quality, stage1_hint_label=None, stage1_confidence=None):
            raise SpeciesClassifierUnavailableError("BioCLIP weights missing")

    det_gated = _wire_stubbed_detector(
        monkeypatch,
        stage1_names={0: "dog"},
        stage1_boxes=[_BoxObj(0, 0.81, [20, 20, 180, 150])],
        stage2_classifier=_BrokenClassifier(),
    )
    _patch_upload_detector(monkeypatch, det_gated)
    resp = multistage_client.post(
        "/api/v1/detections/upload",
        files={"file": ("tiger_coco_gated.jpg", _photo_like_image(), "image/jpeg")},
        data={"road_segment_id": "1"},
    )
    assert resp.status_code == 200
    obj = resp.json()["detected_objects"][0]
    assert obj["mapped_species"] == "unknown"
    assert obj["display_species_name"] == UNKNOWN_SPECIES_LABEL
    assert obj["identification_status"] == "unknown_insufficient_evidence"
