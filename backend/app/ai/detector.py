"""Multi-stage wildlife localization (YOLOE / MegaDetector / YOLO) and species identification service.

Architecture Overview:
- Stage 1 (Localization): Prefers Ultralytics YOLOE (`yoloe-11s-seg.pt`, ~26.5 MB open-vocabulary
  architecture supporting custom animal, human, vehicle, and animal-face prompts without COCO's
  10-animal ceiling). Supports configurable MegaDetector adapter or COCO YOLOv8n fallback.
- Stage 2 (Taxonomic Species Identification): Crops each localized animal independently and runs
  BioCLIP (`hf-hub:imageomics/bioclip`, ViT-B/16 trained on TreeOfLife-10M) — or optional Google
  SpeciesNet adapter — across curated wildlife taxa with domain (photo vs illustration) checks,
  blur/low-light/partial-visibility inspection, and calibrated unknown abstention.
- Safety Guarantee: Unsupported or low-evidence crops never fall back silently to COCO labels
  such as 'dog'; they explicitly return `"Unknown species — insufficient visual evidence"`.
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

from app.ai.image_quality import (
    ImageQualityReport,
    analyze_image_quality,
    crop_region_with_padding,
    to_quality_dict,
)
from app.ai.species_classifier import (
    BIOCLIP_MODEL_ID,
    SPECIESNET_MODEL_ID,
    UNKNOWN_SPECIES_LABEL,
    BaseSpeciesClassifier,
    SpeciesClassifierUnavailableError,
    SpeciesNetCropClassifier,
    apply_coco_fallback_safety,
    bioclip_species_classifier,
    get_default_species_classifier,
)
from app.config import settings

logger = logging.getLogger("wildlink.detector")

# Standard COCO animal class names (COCO IDs 14..23) -> legacy mapping helper
COCO_ANIMAL_CLASS_MAP: dict[str, str] = {
    "bird": "bird",
    "cat": "cat",
    "dog": "dog",
    "horse": "horse",
    "sheep": "sheep",
    "cow": "cattle",
    "elephant": "elephant",
    "bear": "bear",
    "zebra": "zebra",
    "giraffe": "giraffe",
}

CUSTOM_WILDLIFE_CLASSES: set[str] = {
    "tiger",
    "leopard",
    "lion",
    "elephant",
    "deer",
    "sambar",
    "spotted_deer",
    "wild_boar",
    "boar",
    "bear",
    "zebra",
    "giraffe",
    "rhino",
    "moose",
    "kangaroo",
    "gaur",
    "nilgai",
    "elk",
    "bison",
    "jaguar",
    "cougar",
    "tapir",
    "capybara",
    "hippopotamus",
    "cape_buffalo",
    "impala",
    "wolf",
    "jackal",
    "fox",
    "monkey",
    "wombat",
    "koala",
    "peacock",
    "hare",
    "cattle",
    "animal",
    "wild_animal",
    "wildlife",
}

SUPPORTED_YOLO_ANIMAL_CLASSES: list[str] = sorted(COCO_ANIMAL_CLASS_MAP.keys())

# Stage 1 open-vocabulary YOLOE localization prompts (animals vs non-animal distractors)
STAGE1_ANIMAL_PROMPTS: list[str] = [
    "wild animal",
    "tiger",
    "leopard",
    "lion",
    "elephant",
    "deer",
    "wild boar",
    "bear",
    "zebra",
    "giraffe",
    "rhinoceros",
    "moose",
    "kangaroo",
    "wolf",
    "fox",
    "monkey",
    "cattle",
    "horse",
    "sheep",
    "dog",
    "cat",
    "bird",
]
STAGE1_NON_ANIMAL_PROMPTS: list[str] = [
    "person",
    "human",
    "car",
    "truck",
    "bus",
    "motorcycle",
    "bicycle",
]
STAGE1_FACE_PROMPTS: list[str] = ["animal face", "animal head"]

DETECTION_LIMITATIONS: list[str] = [
    (
        "Stage 1 localizes candidate animals using open-vocabulary YOLOE (or fallback YOLO), "
        "separating wildlife from people and vehicles."
    ),
    (
        "Stage 2 classifies each crop via BioCLIP (TreeOfLife-10M); ambiguous, blurry, distant, "
        "or unsupported crops return 'Unknown species — insufficient visual evidence' rather than guessing."
    ),
    (
        "Artwork/illustrations are flagged and excluded from automated road alerts and real incident counts. "
        "Automated detections never constitute verified collision incidents."
    ),
]


class YoloModelUnavailableError(RuntimeError):
    """Raised when localization/classification dependencies or weights cannot load."""


@dataclass(frozen=True)
class DetectedAnimalObject:
    """Single detected animal instance with multi-stage localization & species identification."""

    raw_class_name: str
    mapped_species: str
    confidence: float
    bbox: list[float]  # [x1, y1, x2, y2] in pixel coordinates
    is_supported_class: bool
    display_species_name: str | None = None
    scientific_name: str | None = None
    localization_confidence: float | None = None
    species_confidence: float | None = None
    identification_status: str = "identified"
    face_bbox: list[float] | None = None
    top_candidates: list[dict[str, Any]] = field(default_factory=list)
    uncertainty_reason: str | None = None
    is_illustration: bool = False
    quality_warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class YoloInferenceOutput:
    """Complete structured output from the multi-stage wildlife detection pipeline."""

    detections: list[DetectedAnimalObject]
    ignored_non_animal_classes: list[str]
    unsupported_classes_seen: list[str]
    confidence_threshold: float
    model_name: str
    model_type: str
    supported_classes: list[str]
    limitations: list[str]
    stage1_model_name: str | None = None
    stage2_model_name: str | None = None
    model_version: str = "multistage_yoloe_bioclip_v1"
    is_illustration_detected: bool = False
    illustration_confidence: float = 0.0
    image_quality: dict[str, Any] = field(default_factory=dict)
    pipeline_stage_summary: str = ""


class BaseAnimalDetector(Protocol):
    """Protocol allowing drop-in replacement with custom wildlife detectors."""

    def detect_image(
        self,
        image_path: Path,
        *,
        confidence_threshold: float | None = None,
    ) -> YoloInferenceOutput:
        """Run animal localization and species identification on a validated image file."""


def _map_detected_class(raw_label: str) -> tuple[str | None, bool, bool]:
    """Map raw detector label cleanly without fabricating wildlife species.

    Returns (mapped_species, is_supported_animal_class, is_non_animal_object).
    """
    normalized = raw_label.strip().lower().replace(" ", "_")
    if normalized in COCO_ANIMAL_CLASS_MAP:
        return COCO_ANIMAL_CLASS_MAP[normalized], True, False
    if normalized in CUSTOM_WILDLIFE_CLASSES:
        return normalized, True, False

    known_non_animals = {
        "person",
        "human",
        "bicycle",
        "car",
        "motorcycle",
        "bus",
        "train",
        "truck",
        "vehicle",
        "boat",
        "traffic_light",
        "stop_sign",
        "bench",
        "backpack",
        "umbrella",
    }
    if normalized in known_non_animals:
        return None, False, True

    return None, False, False


def _box_iou(box_a: list[float], box_b: list[float]) -> float:
    x1 = max(box_a[0], box_b[0])
    y1 = max(box_a[1], box_b[1])
    x2 = min(box_a[2], box_b[2])
    y2 = min(box_a[3], box_b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    area_a = max(1e-6, (box_a[2] - box_a[0]) * (box_a[3] - box_a[1]))
    area_b = max(1e-6, (box_b[2] - box_b[0]) * (box_b[3] - box_b[1]))
    return inter / (area_a + area_b - inter)


def _deduplicate_candidate_boxes(
    candidates: list[dict[str, Any]], *, iou_threshold: float = 0.50
) -> list[dict[str, Any]]:
    """Merge heavily overlapping prompt detections on the same animal instance."""
    ordered = sorted(candidates, key=lambda item: item["confidence"], reverse=True)
    kept: list[dict[str, Any]] = []
    for item in ordered:
        if any(_box_iou(item["bbox"], prev["bbox"]) >= iou_threshold for prev in kept):
            continue
        kept.append(item)
    return kept


class YoloAnimalDetector:
    """Thread-safe Multi-Stage Wildlife Detector (Stage 1 Localizer + Stage 2 Taxonomic Classifier)."""

    def __init__(
        self,
        *,
        model_path: str | None = None,
        megadetector_model_path: str | None = None,
        yoloe_model_path: str | None = None,
        default_confidence: float | None = None,
        iou_threshold: float | None = None,
        auto_download: bool | None = None,
        classifier: BaseSpeciesClassifier | None = None,
        enable_stage2: bool | None = None,
        detect_faces: bool | None = None,
        ai_enabled: bool | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._model: Any = None
        self._face_model: Any = None
        self._active_localizer_type: str = "unloaded"
        self._active_model_name: str = ""
        self._cached_import_error: str | None = None
        self._ai_enabled_override = ai_enabled

        self.model_path = model_path or settings.yolo_model_path
        self.explicit_model_override = model_path is not None
        self.megadetector_model_path = (
            megadetector_model_path or settings.megadetector_model_path
        )
        self.yoloe_model_path = yoloe_model_path or settings.yoloe_model_path
        self.default_confidence = (
            default_confidence
            if default_confidence is not None
            else settings.yolo_confidence_threshold
        )
        self.iou_threshold = (
            iou_threshold if iou_threshold is not None else settings.yolo_iou_threshold
        )
        self.auto_download = (
            auto_download if auto_download is not None else settings.yolo_auto_download
        )
        self.enable_stage2 = (
            enable_stage2
            if enable_stage2 is not None
            else (
                settings.detector_pipeline_mode == "multistage"
                and settings.species_classifier_backend != "disabled"
            )
        )
        self.detect_faces = (
            detect_faces if detect_faces is not None else settings.detect_animal_faces
        )
        self._classifier: BaseSpeciesClassifier = (
            classifier if classifier is not None else get_default_species_classifier()
        )

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def is_ai_enabled(self) -> bool:
        if self._ai_enabled_override is not None:
            return self._ai_enabled_override
        return settings.is_ai_detection_active

    def _ensure_ai_enabled(self) -> None:
        if not self.is_ai_enabled:
            raise YoloModelUnavailableError(
                "Wildlife AI vision inference is disabled in API-only mode "
                "(AI_DETECTION_ENABLED=false or DETECTOR_PIPELINE_MODE=api_only). "
                "Core WILDLINK APIs (incidents, map, geography, risk estimation, prevention, analytics) remain operational; "
                "enable AI inference on a 2 GB+ RAM instance with external MegaDetector and SpeciesNet weights configured."
            )

    @staticmethod
    def _infer_kind_from_filename(filename: str) -> str:
        lowered = filename.lower()
        if "mdv" in lowered or "megadetector" in lowered:
            return "megadetector"
        if "yoloe" in lowered:
            return "yoloe"
        return "yolo_coco"

    def _resolve_stage1_target(self) -> tuple[str, str]:
        """Choose Stage 1 model source: explicit override -> MegaDetector v6 -> YOLOE -> COCO YOLO."""
        if self.explicit_model_override:
            explicit = Path(self.model_path)
            kind = self._infer_kind_from_filename(explicit.name)
            if explicit.exists() and explicit.is_file():
                return kind, str(explicit.resolve())
            if self.auto_download:
                explicit.parent.mkdir(parents=True, exist_ok=True)
                return kind, str(explicit)
            raise YoloModelUnavailableError(
                f"YOLO weights file not found for '{explicit.name}'. "
                "Set YOLO_MODEL_PATH to a valid .pt weights file (e.g., backend/artifacts/MDV6-yolov10-c.pt) "
                "or set YOLO_AUTO_DOWNLOAD=true when internet access is available."
            )

        backend_pref = (settings.localizer_backend or "megadetector").strip().lower()
        if backend_pref in {"megadetector", "auto"}:
            md_candidate = Path(self.megadetector_model_path)
            if md_candidate.exists() and md_candidate.is_file() and md_candidate.stat().st_size > 1_000_000:
                return "megadetector", str(md_candidate.resolve())

        if backend_pref in {"yoloe", "auto"}:
            yoloe_candidate = Path(self.yoloe_model_path)
            if yoloe_candidate.exists() and yoloe_candidate.is_file() and yoloe_candidate.stat().st_size > 1_000_000:
                return "yoloe", str(yoloe_candidate.resolve())

        yolo_candidate = Path(self.model_path)
        if yolo_candidate.exists() and yolo_candidate.is_file():
            return "yolo_coco", str(yolo_candidate.resolve())

        if self.auto_download:
            if backend_pref == "yoloe":
                Path(self.yoloe_model_path).parent.mkdir(parents=True, exist_ok=True)
                return "yoloe", str(self.yoloe_model_path)
            yolo_candidate.parent.mkdir(parents=True, exist_ok=True)
            return "yolo_coco", str(yolo_candidate)

        raise YoloModelUnavailableError(
            "Stage 1 detector weights not found at configured external model locations "
            "(checked MEGADETECTOR_MODEL_PATH, YOLOE_MODEL_PATH, YOLO_MODEL_PATH, and MODEL_STORAGE_DIR). "
            "Mount or provide external weights under MODEL_STORAGE_DIR (or run in API-only mode with AI_DETECTION_ENABLED=false)."
        )

    def load_model(self) -> Any:
        """Load Stage 1 localization model (MegaDetector v6 / YOLOE / YOLO fallback)."""
        self._ensure_ai_enabled()
        with self._lock:
            if self._model is not None:
                return self._model
            if self._cached_import_error is not None:
                raise YoloModelUnavailableError(self._cached_import_error)

            backend_kind, model_source = self._resolve_stage1_target()
            model_name = Path(model_source).name

            ultralytics_dir = settings.artifacts_dir / ".ultralytics"
            ultralytics_dir.mkdir(parents=True, exist_ok=True)
            os.environ.setdefault("YOLO_CONFIG_DIR", str(ultralytics_dir))
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

            try:
                import numpy  # noqa: F401
                import torch  # noqa: F401
                from ultralytics import YOLO, YOLOE
            except Exception as exc:
                logger.warning("Ultralytics/PyTorch import failed: %s", exc)
                err_text = str(exc)
                if (
                    "4551" in err_text
                    or "Application Control" in err_text
                    or "initialized once per process" in err_text
                ):
                    msg = (
                        "Windows Application Control policy blocked PyTorch native DLLs "
                        "(WinError 4551 on torch_python.dll). Live detection requires "
                        "Docker (backend/Dockerfile) or permitting backend/.venv PyTorch DLLs."
                    )
                else:
                    msg = (
                        "Ultralytics/PyTorch runtime failed to load. "
                        "Verify backend/.venv dependencies (ultralytics, torch, torchvision, opencv-python)."
                    )
                self._cached_import_error = msg
                raise YoloModelUnavailableError(msg) from exc

            try:
                if backend_kind == "megadetector":
                    self._model = YOLO(model_source)
                    self._active_localizer_type = "megadetector"
                    self._active_model_name = model_name
                    self._face_model = None
                elif backend_kind == "yoloe":
                    try:
                        yoloe_model = YOLOE(model_source)
                        prompt_classes = STAGE1_ANIMAL_PROMPTS + STAGE1_NON_ANIMAL_PROMPTS
                        yoloe_model.set_classes(
                            prompt_classes, yoloe_model.get_text_pe(prompt_classes)
                        )
                        self._model = yoloe_model
                        self._active_localizer_type = "yoloe"
                        self._active_model_name = model_name
                        if self.detect_faces:
                            try:
                                face_m = YOLOE(model_source)
                                face_m.set_classes(
                                    STAGE1_FACE_PROMPTS, face_m.get_text_pe(STAGE1_FACE_PROMPTS)
                                )
                                self._face_model = face_m
                            except Exception as face_exc:
                                logger.warning("Optional face localizer disabled: %s", face_exc)
                                self._face_model = None
                    except Exception as yoloe_exc:
                        fallback_yolo = Path(self.model_path)
                        if not self.explicit_model_override and fallback_yolo.exists():
                            logger.warning(
                                "YOLOE initialization failed (%s); falling back to '%s' for Stage 1 localization.",
                                yoloe_exc,
                                fallback_yolo.name,
                            )
                            self._model = YOLO(str(fallback_yolo.resolve()))
                            self._active_localizer_type = "yolo_coco"
                            self._active_model_name = fallback_yolo.name
                        else:
                            raise
                else:
                    self._model = YOLO(model_source)
                    self._active_localizer_type = "yolo_coco"
                    self._active_model_name = model_name
            except Exception as exc:
                logger.warning("Failed to load localization weights '%s': %s", model_source, exc)
                raise YoloModelUnavailableError(
                    f"Failed to load detector weights '{model_name}': {exc}"
                ) from exc

            return self._model

    def _detect_face_in_crop(
        self,
        crop_pil: Image.Image,
        crop_origin_xy: tuple[int, int],
        full_size: tuple[int, int],
    ) -> list[float] | None:
        """Optionally locate an animal face/head box inside an animal crop."""
        if not self.detect_faces or self._face_model is None:
            return None
        try:
            face_results = self._face_model.predict(
                source=crop_pil,
                conf=0.20,
                iou=0.45,
                verbose=False,
            )
            best_box: list[float] | None = None
            best_score = 0.0
            ox, oy = crop_origin_xy
            fw, fh = full_size
            for res in face_results:
                boxes = getattr(res, "boxes", None)
                if boxes is None:
                    continue
                for box in boxes:
                    score = float(box.conf[0].item())
                    if score > best_score:
                        x1, y1, x2, y2 = box.xyxy[0].tolist()
                        best_score = score
                        best_box = [
                            round(max(0.0, min(float(fw), ox + float(x1))), 2),
                            round(max(0.0, min(float(fh), oy + float(y1))), 2),
                            round(max(0.0, min(float(fw), ox + float(x2))), 2),
                            round(max(0.0, min(float(fh), oy + float(y2))), 2),
                        ]
            return best_box
        except Exception:
            return None

    def detect_image(
        self,
        image_path: Path,
        *,
        confidence_threshold: float | None = None,
    ) -> YoloInferenceOutput:
        """Run Stage 1 localization + Stage 2 species identification with uncertainty safety gates."""
        self._ensure_ai_enabled()
        conf = (
            confidence_threshold
            if confidence_threshold is not None
            else self.default_confidence
        )
        model = self.load_model()

        with Image.open(image_path) as opened:
            full_pil = opened.convert("RGB")
        full_w, full_h = full_pil.size
        full_quality = analyze_image_quality(pil_image=full_pil)

        try:
            results = model.predict(
                source=str(image_path),
                conf=conf,
                iou=self.iou_threshold,
                verbose=False,
            )
        except Exception as exc:
            logger.warning("Stage 1 inference failed on '%s': %s", image_path.name, exc)
            raise YoloModelUnavailableError(
                f"Wildlife detector inference failed on uploaded image '{image_path.name}'."
            ) from exc

        raw_animal_candidates: list[dict[str, Any]] = []
        ignored_non_animals: set[str] = set()
        unsupported_stage1_labels: set[str] = set()

        model_names: dict[int, str] = getattr(model, "names", {}) or {}
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            for box in boxes:
                cls_id = int(box.cls[0].item())
                score = round(float(box.conf[0].item()), 4)
                coords = [round(float(v), 2) for v in box.xyxy[0].tolist()]
                raw_label = str(model_names.get(cls_id, f"class_{cls_id}"))

                mapped, is_supported, is_non_animal = _map_detected_class(raw_label)
                if is_non_animal:
                    ignored_non_animals.add(raw_label)
                elif is_supported and mapped is not None:
                    raw_animal_candidates.append(
                        {"raw_label": raw_label, "confidence": score, "bbox": coords}
                    )
                else:
                    unsupported_stage1_labels.add(raw_label)

        deduped_animals = _deduplicate_candidate_boxes(raw_animal_candidates)

        # Stage 2 domain check (photo vs illustration)
        stage2_model_label: str | None = None
        stage2_error: str | None = None
        full_is_illustration = full_quality.is_illustration_heuristic
        illustration_conf = full_quality.illustration_confidence_hint

        if self.enable_stage2:
            try:
                is_ill, ill_prob = self._classifier.check_image_domain(
                    full_pil, quality=full_quality
                )
                full_is_illustration = is_ill
                illustration_conf = ill_prob
                stage2_model_label = getattr(self._classifier, "model_id", BIOCLIP_MODEL_ID)
            except SpeciesClassifierUnavailableError as exc:
                stage2_error = str(exc)
                logger.warning("Stage 2 classifier unavailable: %s", exc)
            except Exception as exc:
                stage2_error = f"Stage 2 domain check failed ({type(exc).__name__}): {exc}"
                logger.warning(stage2_error)

        detections: list[DetectedAnimalObject] = []
        any_crop_illustration = full_is_illustration

        for cand in deduped_animals:
            bbox = cand["bbox"]
            stage1_label = cand["raw_label"]
            stage1_conf = cand["confidence"]

            crop_pil = crop_region_with_padding(full_pil, bbox, pad_ratio=0.08)
            crop_origin = (
                max(0, int(round(bbox[0] - max(1.0, bbox[2] - bbox[0]) * 0.08))),
                max(0, int(round(bbox[1] - max(1.0, bbox[3] - bbox[1]) * 0.08))),
            )
            crop_quality = analyze_image_quality(
                pil_image=crop_pil,
                bbox=bbox,
                full_size=(full_w, full_h),
            )
            face_bbox = self._detect_face_in_crop(crop_pil, crop_origin, (full_w, full_h))

            if self.enable_stage2 and stage2_error is None:
                try:
                    cls_res = self._classifier.classify_crop(
                        crop_pil,
                        quality=crop_quality,
                        stage1_hint_label=stage1_label,
                        stage1_confidence=stage1_conf,
                    )
                except SpeciesClassifierUnavailableError as exc:
                    stage2_error = str(exc)
                    cls_res = apply_coco_fallback_safety(
                        raw_coco_label=stage1_label,
                        stage1_confidence=stage1_conf,
                        quality=crop_quality,
                        classifier_error=stage2_error,
                    )
            else:
                cls_res = apply_coco_fallback_safety(
                    raw_coco_label=stage1_label,
                    stage1_confidence=stage1_conf,
                    quality=crop_quality,
                    classifier_error=stage2_error or "Stage 2 classifier disabled",
                )

            if cls_res.identification_status == "non_animal_filtered" or cls_res.species_code in {
                "__human__",
                "__vehicle__",
            }:
                ignored_non_animals.add(
                    "person" if cls_res.species_code == "__human__" else "vehicle"
                )
                continue

            if cls_res.is_illustration:
                any_crop_illustration = True

            is_known_species = cls_res.species_code != "unknown"
            merged_warnings = list(
                dict.fromkeys([*full_quality.quality_warnings, *crop_quality.quality_warnings])
            )
            detections.append(
                DetectedAnimalObject(
                    raw_class_name=stage1_label,
                    mapped_species=cls_res.species_code,
                    confidence=cls_res.confidence,
                    bbox=bbox,
                    is_supported_class=is_known_species,
                    display_species_name=cls_res.display_label,
                    scientific_name=cls_res.scientific_name,
                    localization_confidence=stage1_conf,
                    species_confidence=cls_res.confidence,
                    identification_status=cls_res.identification_status,
                    face_bbox=face_bbox,
                    top_candidates=[
                        {
                            "species_code": c.species_code,
                            "display_name": c.display_name,
                            "scientific_name": c.scientific_name,
                            "confidence": c.confidence,
                        }
                        for c in cls_res.top_candidates
                    ],
                    uncertainty_reason=cls_res.uncertainty_reason,
                    is_illustration=cls_res.is_illustration or full_is_illustration,
                    quality_warnings=merged_warnings,
                )
            )

        from app.ai.species_classifier import VERIFIED_CLASSIFIER_SPECIES_CODES

        stage1_name = self._active_model_name or Path(self.model_path).name
        supported_list = (
            list(VERIFIED_CLASSIFIER_SPECIES_CODES)
            if (self.enable_stage2 and stage2_error is None)
            else SUPPORTED_YOLO_ANIMAL_CLASSES
        )
        limitations = list(DETECTION_LIMITATIONS)
        if stage2_error:
            limitations.append(
                f"Stage 2 classifier fallback active: {stage2_error}"
            )
        if any_crop_illustration:
            limitations.append(
                "Uploaded image flagged as illustration/artwork; excluded from automated wildlife incident & alert workflows."
            )

        summary = (
            f"Stage 1 ({stage1_name}) -> "
            + (
                f"Stage 2 ({stage2_model_label})"
                if stage2_model_label
                else "Stage 2 Unavailable (Safety Unknown Gate Active)"
            )
        )

        stage2_tag = (
            "speciesnet"
            if isinstance(self._classifier, SpeciesNetCropClassifier)
            else "bioclip"
        )
        return YoloInferenceOutput(
            detections=detections,
            ignored_non_animal_classes=sorted(ignored_non_animals),
            unsupported_classes_seen=sorted(unsupported_stage1_labels),
            confidence_threshold=conf,
            model_name=stage2_model_label or stage1_name,
            model_type=f"{self._active_localizer_type}+{stage2_tag if stage2_model_label else 'gated'}",
            supported_classes=supported_list,
            limitations=limitations,
            stage1_model_name=stage1_name,
            stage2_model_name=stage2_model_label,
            model_version=f"multistage_{self._active_localizer_type}_{stage2_tag if stage2_model_label else 'gated'}_v1",
            is_illustration_detected=any_crop_illustration,
            illustration_confidence=illustration_conf,
            image_quality=to_quality_dict(full_quality),
            pipeline_stage_summary=summary,
        )


yolo_animal_detector = YoloAnimalDetector()
