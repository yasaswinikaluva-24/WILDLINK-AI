"""Stage 2 wildlife species identification using BioCLIP (TreeOfLife-10M) and pluggable SpeciesNet adapter."""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

from app.ai.image_quality import ImageQualityReport, analyze_image_quality
from app.config import settings

logger = logging.getLogger("wildlink.classifier")

UNKNOWN_SPECIES_LABEL = "Unknown species — insufficient visual evidence"
BIOCLIP_MODEL_ID = "hf-hub:imageomics/bioclip"
SPECIESNET_MODEL_ID = "google/speciesnet-v4.0.2a-always-crop"
SPECIESNET_IMG_SIZE = 480


@dataclass(frozen=True)
class SpeciesLabelDefinition:
    """Verified label entry with taxonomic prompt templates for open-set wildlife classification."""

    species_code: str
    display_name: str
    scientific_name: str
    prompts: tuple[str, ...]
    is_wildlife: bool = True


VERIFIED_SPECIES_CATALOGUE: tuple[SpeciesLabelDefinition, ...] = (
    # Priority road-safety & requested evaluation species (Task 3)
    SpeciesLabelDefinition(
        "tiger",
        "Tiger",
        "Panthera tigris",
        ("a wildlife photograph of a tiger, Panthera tigris, orange fur with dark vertical stripes",),
    ),
    SpeciesLabelDefinition(
        "leopard",
        "Leopard",
        "Panthera pardus",
        ("a wildlife photograph of a leopard, Panthera pardus, spotted rosettes coat",),
    ),
    SpeciesLabelDefinition(
        "lion",
        "Lion",
        "Panthera leo",
        ("a wildlife photograph of a lion, Panthera leo, tawny coat or lion mane",),
    ),
    SpeciesLabelDefinition(
        "elephant",
        "Elephant",
        "Elephas maximus / Loxodonta africana",
        ("a wildlife photograph of an elephant with trunk and large ears",),
    ),
    SpeciesLabelDefinition(
        "deer",
        "Deer (Generic Cervid)",
        "Cervidae",
        ("a wildlife photograph of a deer in nature, Cervidae",),
    ),
    SpeciesLabelDefinition(
        "sambar",
        "Sambar Deer",
        "Rusa unicolor",
        ("a wildlife photograph of a sambar deer, Rusa unicolor, dark brown forest deer",),
    ),
    SpeciesLabelDefinition(
        "spotted_deer",
        "Spotted Deer (Chital)",
        "Axis axis",
        ("a wildlife photograph of a spotted deer chital, Axis axis, white spots on reddish coat",),
    ),
    SpeciesLabelDefinition(
        "wild_boar",
        "Wild Boar",
        "Sus scrofa",
        ("a wildlife photograph of a wild boar, Sus scrofa, bristled pig with tusks",),
    ),
    SpeciesLabelDefinition(
        "bear",
        "Bear",
        "Ursidae",
        ("a wildlife photograph of a bear, Ursidae, black bear brown bear or sloth bear",),
    ),
    SpeciesLabelDefinition(
        "zebra",
        "Zebra",
        "Equus quagga",
        ("a wildlife photograph of a zebra with black and white stripes, Equus quagga",),
    ),
    SpeciesLabelDefinition(
        "giraffe",
        "Giraffe",
        "Giraffa camelopardalis",
        ("a wildlife photograph of a giraffe with long neck and spotted coat",),
    ),
    SpeciesLabelDefinition(
        "rhino",
        "Rhinoceros",
        "Rhinocerotidae",
        ("a wildlife photograph of a rhinoceros with horn and thick grey hide",),
    ),
    SpeciesLabelDefinition(
        "moose",
        "Moose",
        "Alces alces",
        ("a wildlife photograph of a moose, Alces alces, large dark cervid with broad antlers",),
    ),
    SpeciesLabelDefinition(
        "kangaroo",
        "Kangaroo",
        "Macropodidae",
        ("a wildlife photograph of a kangaroo or wallaby with large hind legs and tail",),
    ),
    # Regional road wildlife across all 6 inhabited continents
    SpeciesLabelDefinition(
        "gaur",
        "Indian Gaur",
        "Bos gaurus",
        ("a wildlife photograph of an Indian gaur bison, Bos gaurus",),
    ),
    SpeciesLabelDefinition(
        "nilgai",
        "Nilgai",
        "Boselaphus tragocamelus",
        ("a wildlife photograph of a nilgai antelope, Boselaphus tragocamelus",),
    ),
    SpeciesLabelDefinition(
        "elk",
        "Elk (Wapiti)",
        "Cervus canadensis",
        ("a wildlife photograph of a North American elk wapiti, Cervus canadensis",),
    ),
    SpeciesLabelDefinition(
        "bison",
        "Bison",
        "Bison bison / Bison bonasus",
        ("a wildlife photograph of a wild bison buffalo, Bison",),
    ),
    SpeciesLabelDefinition(
        "jaguar",
        "Jaguar",
        "Panthera onca",
        ("a wildlife photograph of a jaguar, Panthera onca, stocky spotted cat",),
    ),
    SpeciesLabelDefinition(
        "cougar",
        "Cougar / Puma",
        "Puma concolor",
        ("a wildlife photograph of a cougar puma mountain lion, Puma concolor",),
    ),
    SpeciesLabelDefinition(
        "tapir",
        "Tapir",
        "Tapirus",
        ("a wildlife photograph of a tapir, Tapirus",),
    ),
    SpeciesLabelDefinition(
        "capybara",
        "Capybara",
        "Hydrochoerus hydrochaeris",
        ("a wildlife photograph of a capybara, Hydrochoerus hydrochaeris",),
    ),
    SpeciesLabelDefinition(
        "hippopotamus",
        "Hippopotamus",
        "Hippopotamus amphibius",
        ("a wildlife photograph of a hippopotamus, Hippopotamus amphibius",),
    ),
    SpeciesLabelDefinition(
        "cape_buffalo",
        "African Cape Buffalo",
        "Syncerus caffer",
        ("a wildlife photograph of an African cape buffalo, Syncerus caffer",),
    ),
    SpeciesLabelDefinition(
        "impala",
        "Impala / Antelope",
        "Aepyceros melampus",
        ("a wildlife photograph of an impala or savanna antelope",),
    ),
    SpeciesLabelDefinition(
        "wolf",
        "Wolf",
        "Canis lupus",
        ("a wildlife photograph of a wild gray wolf, Canis lupus",),
    ),
    SpeciesLabelDefinition(
        "jackal",
        "Jackal",
        "Canis aureus",
        ("a wildlife photograph of a golden or black-backed jackal, Canis aureus",),
    ),
    SpeciesLabelDefinition(
        "fox",
        "Fox",
        "Vulpes vulpes",
        ("a wildlife photograph of a wild fox, Vulpes vulpes",),
    ),
    SpeciesLabelDefinition(
        "monkey",
        "Monkey / Primate",
        "Cercopithecidae",
        ("a wildlife photograph of a monkey macaque or baboon",),
    ),
    SpeciesLabelDefinition(
        "wombat",
        "Wombat",
        "Vombatus ursinus",
        ("a wildlife photograph of a wombat, Vombatus ursinus",),
    ),
    SpeciesLabelDefinition(
        "koala",
        "Koala",
        "Phascolarctos cinereus",
        ("a wildlife photograph of a koala, Phascolarctos cinereus",),
    ),
    SpeciesLabelDefinition(
        "peacock",
        "Peafowl",
        "Pavo cristatus",
        ("a wildlife photograph of a peacock peafowl, Pavo cristatus",),
    ),
    SpeciesLabelDefinition(
        "bird",
        "Bird (General Avian)",
        "Aves",
        ("a photograph of a wild bird in flight or perched, Aves",),
    ),
    SpeciesLabelDefinition(
        "hare",
        "Hare / Rabbit",
        "Leporidae",
        ("a wildlife photograph of a wild hare or rabbit, Leporidae",),
    ),
    # Domestic / roadside contrast classes (prevent false wild cat -> dog mistakes!)
    SpeciesLabelDefinition(
        "dog",
        "Domestic Dog",
        "Canis lupus familiaris",
        ("a photograph of a domestic pet dog or street dog, Canis familiaris",),
        is_wildlife=False,
    ),
    SpeciesLabelDefinition(
        "cat",
        "Domestic Cat",
        "Felis catus",
        ("a photograph of a small domestic house cat, Felis catus",),
        is_wildlife=False,
    ),
    SpeciesLabelDefinition(
        "cattle",
        "Cattle / Cow",
        "Bos taurus / Bos indicus",
        ("a photograph of domestic cattle or cow, Bos taurus",),
        is_wildlife=False,
    ),
    SpeciesLabelDefinition(
        "horse",
        "Horse",
        "Equus ferus caballus",
        ("a photograph of a horse, Equus caballus",),
        is_wildlife=False,
    ),
    SpeciesLabelDefinition(
        "sheep",
        "Sheep / Goat",
        "Ovis aries / Capra hircus",
        ("a photograph of domestic sheep or goat",),
        is_wildlife=False,
    ),
)

SPECIES_DEFINITION_BY_CODE: dict[str, SpeciesLabelDefinition] = {
    item.species_code: item for item in VERIFIED_SPECIES_CATALOGUE
}

VERIFIED_CLASSIFIER_SPECIES_CODES: list[str] = [
    item.species_code for item in VERIFIED_SPECIES_CATALOGUE
]

DOMAIN_CHECK_PROMPTS: tuple[str, ...] = (
    "a real camera-trap or field photograph of an animal in nature",
    "a drawing, digital illustration, painting, clipart, or cartoon sketch of an animal",
)


class SpeciesClassifierUnavailableError(RuntimeError):
    """Raised when Stage 2 species classifier weights or dependencies cannot load."""


@dataclass(frozen=True)
class SpeciesCandidateScore:
    """Single candidate taxonomic match from Stage 2 species classification."""

    species_code: str
    display_name: str
    scientific_name: str
    confidence: float


@dataclass(frozen=True)
class SpeciesClassificationResult:
    """Calibrated output from classifying a localized animal crop."""

    species_code: str  # canonical code or 'unknown'
    display_label: str  # e.g. 'Tiger (Panthera tigris)' or UNKNOWN_SPECIES_LABEL
    scientific_name: str | None
    confidence: float
    identification_status: str  # identified | uncertain_needs_review | unknown_insufficient_evidence
    top_candidates: list[SpeciesCandidateScore]
    is_illustration: bool
    illustration_confidence: float
    uncertainty_reason: str | None
    model_name: str
    model_version: str


class BaseSpeciesClassifier(Protocol):
    """Protocol allowing drop-in swap between BioCLIP, SpeciesNet, or test doubles."""

    def classify_crop(
        self,
        crop_image: Image.Image,
        *,
        quality: ImageQualityReport,
        stage1_hint_label: str | None = None,
        stage1_confidence: float | None = None,
    ) -> SpeciesClassificationResult:
        """Identify wildlife species on a single animal crop cleanly."""

    def check_image_domain(
        self,
        full_image: Image.Image,
        *,
        quality: ImageQualityReport,
    ) -> tuple[bool, float]:
        """Return (is_illustration, illustration_probability) for the full frame."""


class BioClipSpeciesClassifier:
    """Stage 2 taxonomic wildlife classifier backed by BioCLIP (imageomics/bioclip)."""

    def __init__(
        self,
        *,
        model_id: str | None = None,
        min_confidence: float = 0.36,
        confident_threshold: float = 0.60,
        min_margin: float = 0.06,
    ) -> None:
        self._lock = threading.Lock()
        self.model_id = model_id or getattr(settings, "species_classifier_model", BIOCLIP_MODEL_ID)
        self.min_confidence = min_confidence
        self.confident_threshold = confident_threshold
        self.min_margin = min_margin
        self._model: Any = None
        self._preprocess: Any = None
        self._tokenizer: Any = None
        self._species_text_features: Any = None
        self._domain_text_features: Any = None
        self._cached_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load_model(self) -> None:
        """Load BioCLIP weights cleanly and precompute normalized species text embeddings."""
        with self._lock:
            if self._model is not None:
                return
            if self._cached_error is not None:
                raise SpeciesClassifierUnavailableError(self._cached_error)

            hf_cache = settings.artifacts_dir / ".hf_cache"
            hf_cache.mkdir(parents=True, exist_ok=True)
            os.environ.setdefault("HF_HOME", str(hf_cache))

            try:
                import numpy  # noqa: F401
                import torch
                import open_clip
            except Exception as exc:
                msg = (
                    f"BioCLIP dependencies failed to load ({type(exc).__name__}: {exc}). "
                    "Verify open-clip-torch, timm, safetensors, and torch are installed cleanly."
                )
                logger.warning(msg)
                self._cached_error = msg
                raise SpeciesClassifierUnavailableError(msg) from exc

            try:
                model, _, preprocess = open_clip.create_model_and_transforms(self.model_id)
                model.eval()
                tokenizer = open_clip.get_tokenizer(self.model_id)

                prompts = [entry.prompts[0] for entry in VERIFIED_SPECIES_CATALOGUE]
                tokens = tokenizer(prompts)
                domain_tokens = tokenizer(list(DOMAIN_CHECK_PROMPTS))
                with torch.no_grad():
                    sp_feats = model.encode_text(tokens)
                    sp_feats = sp_feats / sp_feats.norm(dim=-1, keepdim=True)
                    dom_feats = model.encode_text(domain_tokens)
                    dom_feats = dom_feats / dom_feats.norm(dim=-1, keepdim=True)

                self._model = model
                self._preprocess = preprocess
                self._tokenizer = tokenizer
                self._species_text_features = sp_feats
                self._domain_text_features = dom_feats
            except Exception as exc:
                msg = (
                    f"Failed to load BioCLIP species weights '{self.model_id}': {exc}. "
                    "Verify model weights are cached in backend/artifacts/.hf_cache or internet access is enabled."
                )
                logger.warning(msg)
                self._cached_error = msg
                raise SpeciesClassifierUnavailableError(msg) from exc

    def _encode_image(self, image: Image.Image) -> Any:
        import torch

        tensor = self._preprocess(image.convert("RGB")).unsqueeze(0)
        with torch.no_grad():
            img_feats = self._model.encode_image(tensor)
            img_feats = img_feats / img_feats.norm(dim=-1, keepdim=True)
        return img_feats

    def check_image_domain(
        self,
        full_image: Image.Image,
        *,
        quality: ImageQualityReport,
    ) -> tuple[bool, float]:
        """Combine BioCLIP photo-vs-illustration classification with pixel flatness heuristic."""
        self.load_model()
        import torch

        img_feats = self._encode_image(full_image)
        with torch.no_grad():
            logits = (100.0 * img_feats @ self._domain_text_features.T).squeeze(0)
            probs = torch.softmax(logits, dim=-1).tolist()
        illustration_prob = float(probs[1])
        combined = min(1.0, max(illustration_prob, quality.illustration_confidence_hint * 0.9))
        # Blend carefully: trigger illustration when BioCLIP strongly flags artwork (>0.65)
        # OR heuristic + BioCLIP both indicate non-photographic artwork.
        is_illustration = (
            illustration_prob >= 0.65
            or (quality.is_illustration_heuristic and illustration_prob >= 0.35)
        )
        return is_illustration, round(combined, 4)

    def classify_crop(
        self,
        crop_image: Image.Image,
        *,
        quality: ImageQualityReport,
        stage1_hint_label: str | None = None,
        stage1_confidence: float | None = None,
    ) -> SpeciesClassificationResult:
        """Classify cropped animal image across curated taxonomy with strict abstention thresholds."""
        self.load_model()
        import torch

        # Check domain (photo vs illustration) on the crop too if needed
        img_feats = self._encode_image(crop_image)
        with torch.no_grad():
            # Slightly softened temperature (55.0 vs raw 100.0) prevents overconfident softmax spikes
            logits = (55.0 * img_feats @ self._species_text_features.T).squeeze(0)
            probs = torch.softmax(logits, dim=-1).tolist()
            dom_logits = (100.0 * img_feats @ self._domain_text_features.T).squeeze(0)
            dom_probs = torch.softmax(dom_logits, dim=-1).tolist()

        crop_ill_prob = round(
            min(1.0, max(float(dom_probs[1]), quality.illustration_confidence_hint * 0.9)), 4
        )
        is_illustration = (
            float(dom_probs[1]) >= 0.68
            or (quality.is_illustration_heuristic and float(dom_probs[1]) >= 0.35)
        )

        scored = sorted(
            zip(VERIFIED_SPECIES_CATALOGUE, probs),
            key=lambda pair: pair[1],
            reverse=True,
        )
        top_candidates = [
            SpeciesCandidateScore(
                species_code=entry.species_code,
                display_name=entry.display_name,
                scientific_name=entry.scientific_name,
                confidence=round(float(prob), 4),
            )
            for entry, prob in scored[:4]
        ]

        best_entry, best_prob = scored[0]
        second_prob = float(scored[1][1]) if len(scored) > 1 else 0.0
        margin = float(best_prob) - second_prob

        # Adjust effective uncertainty threshold when visual evidence is degraded
        uncertainty_reasons: list[str] = []
        effective_min_conf = self.min_confidence
        if quality.blur_label == "severely_blurry":
            effective_min_conf += 0.14
            uncertainty_reasons.append("severe motion blur reduces species separability")
        elif quality.blur_label == "moderate_blur":
            effective_min_conf += 0.05
            uncertainty_reasons.append("moderate blur detected")

        if quality.lighting_label == "low_light":
            effective_min_conf += 0.06
            uncertainty_reasons.append("low-light exposure obscures coat/antler markings")

        if quality.crop_area_ratio < 0.02:
            effective_min_conf += 0.10
            uncertainty_reasons.append("very small/distant crop (<2% frame area)")

        if quality.is_empty_or_uniform:
            return SpeciesClassificationResult(
                species_code="unknown",
                display_label=UNKNOWN_SPECIES_LABEL,
                scientific_name=None,
                confidence=round(float(best_prob), 4),
                identification_status="unknown_insufficient_evidence",
                top_candidates=top_candidates,
                is_illustration=is_illustration,
                illustration_confidence=crop_ill_prob,
                uncertainty_reason="Crop lacks sufficient visual texture or detail.",
                model_name=self.model_id,
                model_version="bioclip_vit_b16_v1",
            )

        if float(best_prob) < effective_min_conf or (
            float(best_prob) < 0.65 and margin < self.min_margin
        ):
            reason = (
                f"Top probability ({best_prob:.2f}) or margin over 2nd class ({margin:.2f}) "
                f"fell below reliability gate ({effective_min_conf:.2f})."
            )
            if uncertainty_reasons:
                reason += " " + "; ".join(uncertainty_reasons) + "."
            return SpeciesClassificationResult(
                species_code="unknown",
                display_label=UNKNOWN_SPECIES_LABEL,
                scientific_name=None,
                confidence=round(float(best_prob), 4),
                identification_status="unknown_insufficient_evidence",
                top_candidates=top_candidates,
                is_illustration=is_illustration,
                illustration_confidence=crop_ill_prob,
                uncertainty_reason=reason,
                model_name=self.model_id,
                model_version="bioclip_vit_b16_v1",
            )

        is_uncertain = (
            float(best_prob) < self.confident_threshold
            or margin < 0.10
            or quality.blur_label == "severely_blurry"
            or quality.edge_clipped
        )
        if is_uncertain:
            if margin < 0.10:
                uncertainty_reasons.append(
                    f"close runner-up candidate: {scored[1][0].display_name} ({second_prob:.2f})"
                )
            if quality.edge_clipped:
                uncertainty_reasons.append("partial animal cropped at frame border")
            status_label = "uncertain_needs_review"
            reason_str = "; ".join(uncertainty_reasons) if uncertainty_reasons else (
                f"Moderate species confidence ({best_prob:.2f}); operator confirmation recommended."
            )
        else:
            status_label = "identified"
            reason_str = None

        return SpeciesClassificationResult(
            species_code=best_entry.species_code,
            display_label=f"{best_entry.display_name} ({best_entry.scientific_name})",
            scientific_name=best_entry.scientific_name,
            confidence=round(float(best_prob), 4),
            identification_status=status_label,
            top_candidates=top_candidates,
            is_illustration=is_illustration,
            illustration_confidence=crop_ill_prob,
            uncertainty_reason=reason_str,
            model_name=self.model_id,
            model_version="bioclip_vit_b16_v1",
        )


def apply_coco_fallback_safety(
    *,
    raw_coco_label: str,
    stage1_confidence: float,
    quality: ImageQualityReport,
    classifier_error: str | None = None,
) -> SpeciesClassificationResult:
    """Never silently trust limited COCO classes when Stage 2 wildlife identification is unavailable."""
    uncertainty = (
        f"Stage 2 wildlife classifier unavailable ({classifier_error or 'not loaded'}). "
        f"COCO baseline matched '{raw_coco_label}', which frequently misclassifies unsupported regional wildlife "
        "(e.g. tigers/leopards as dogs or cats)."
    )
    return SpeciesClassificationResult(
        species_code="unknown",
        display_label=UNKNOWN_SPECIES_LABEL,
        scientific_name=None,
        confidence=round(float(stage1_confidence), 4),
        identification_status="unknown_insufficient_evidence",
        top_candidates=[],
        is_illustration=quality.is_illustration_heuristic,
        illustration_confidence=quality.illustration_confidence_hint,
        uncertainty_reason=uncertainty,
        model_name="coco_fallback_safety_gate",
        model_version="coco_gated_v1",
    )


_SPECIESNET_NON_ANIMAL_COMMON = {"blank", "no cv result"}
_SPECIESNET_HUMAN_COMMON = {"human", "person"}
_SPECIESNET_VEHICLE_COMMON = {"vehicle"}
_SPECIESNET_VAGUE_TAXONOMIES = {
    "animal",
    "mammalia class",
    "carnivora order",
    "artiodactyla order",
    "rodentia order",
    "lagomorpha order",
    "reptilia class",
    "amphibia class",
    "felidae family",
    "canidae family",
    "bovidae family",
    "suidae family",
    "equidae family",
    "cervidae",  # handled explicitly below as deer
}


def _slugify_species_code(common_name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in common_name.strip().lower())
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned.strip("_") or "unknown"


def _map_speciesnet_taxonomy(raw_line: str) -> tuple[str, str, str, bool, bool]:
    """Map a semicolon-delimited SpeciesNet label row into WILDLINK species metadata.

    Returns (species_code, display_name, scientific_name, is_non_animal, is_vague).
    """
    parts = [part.strip() for part in raw_line.split(";")]
    while len(parts) < 7:
        parts.append("")
    _, tax_class, tax_order, tax_family, tax_genus, tax_species, common = parts[:7]
    tax_class_l = tax_class.lower()
    tax_order_l = tax_order.lower()
    tax_family_l = tax_family.lower()
    tax_genus_l = tax_genus.lower()
    tax_species_l = tax_species.lower()
    common_l = common.lower()

    if common_l in _SPECIESNET_HUMAN_COMMON or (tax_genus_l == "homo" and tax_species_l == "sapiens"):
        return ("__human__", "Human", "Homo sapiens", True, False)
    if common_l in _SPECIESNET_VEHICLE_COMMON:
        return ("__vehicle__", "Vehicle", "Vehicle", True, False)
    if common_l in _SPECIESNET_NON_ANIMAL_COMMON or (not common_l and not tax_class_l):
        return ("__blank__", "Blank / Background", "Empty frame", False, True)

    sci_name = " ".join(p for p in (tax_genus.capitalize(), tax_species) if p).strip()
    if not sci_name:
        sci_name = (tax_family or tax_order or tax_class or common).capitalize()

    # Exact canonical WILDLINK species mappings verified against SpeciesNet 2498-label taxonomy
    binomial = (tax_genus_l, tax_species_l)
    exact_binomial_map: dict[tuple[str, str], str] = {
        ("panthera", "tigris"): "tiger",
        ("panthera", "pardus"): "leopard",
        ("panthera", "leo"): "lion",
        ("panthera", "onca"): "jaguar",
        ("puma", "concolor"): "cougar",
        ("elephas", "maximus"): "elephant",
        ("loxodonta", "africana"): "elephant",
        ("loxodonta", "cyclotis"): "elephant",
        ("rusa", "unicolor"): "sambar",
        ("axis", "axis"): "spotted_deer",
        ("cervus", "canadensis"): "elk",
        ("alces", "alces"): "moose",
        ("sus", "scrofa"): "wild_boar",
        ("equus", "quagga"): "zebra",
        ("equus", "grevyi"): "zebra",
        ("equus", "zebra"): "zebra",
        ("giraffa", "camelopardalis"): "giraffe",
        ("bos", "gaurus"): "gaur",
        ("boselaphus", "tragocamelus"): "nilgai",
        ("bison", "bison"): "bison",
        ("bison", "bonasus"): "bison",
        ("hydrochoerus", "hydrochaeris"): "capybara",
        ("hippopotamus", "amphibius"): "hippopotamus",
        ("syncerus", "caffer"): "cape_buffalo",
        ("aepyceros", "melampus"): "impala",
        ("canis", "lupus"): "wolf",
        ("canis", "rufus"): "wolf",
        ("canis", "aureus"): "jackal",
        ("canis", "mesomelas"): "jackal",
        ("canis", "adustus"): "jackal",
        ("canis", "familiaris"): "dog",
        ("felis", "catus"): "cat",
        ("bos", "taurus"): "cattle",
        ("equus", "caballus"): "horse",
        ("ovis", "aries"): "sheep",
        ("capra", "aegagrus hircus"): "sheep",
        ("vombatus", "ursinus"): "wombat",
        ("phascolarctos", "cinereus"): "koala",
        ("pavo", "cristatus"): "peacock",
        ("pavo", "muticus"): "peacock",
    }
    if binomial in exact_binomial_map:
        code = exact_binomial_map[binomial]
        defn = SPECIES_DEFINITION_BY_CODE.get(code)
        return (
            code,
            defn.display_name if defn else common.title(),
            defn.scientific_name if defn else sci_name,
            False,
            False,
        )

    # Helpful family-level rollups for road-safety risk groups
    if tax_family_l == "elephantidae":
        return ("elephant", "Elephant", sci_name, False, False)
    if tax_family_l == "rhinocerotidae":
        return ("rhino", "Rhinoceros", sci_name, False, False)
    if tax_family_l == "giraffidae":
        return ("giraffe", "Giraffe", sci_name, False, False)
    if tax_family_l == "tapiridae":
        return ("tapir", "Tapir", sci_name, False, False)
    if tax_family_l == "macropodidae":
        return ("kangaroo", "Kangaroo / Wallaby", sci_name, False, False)
    if tax_family_l == "cervidae":
        return ("deer", common.title() if tax_genus_l else "Deer (Cervidae)", sci_name, False, False)
    if tax_family_l == "ursidae" and tax_genus_l != "ailuropoda":
        return ("bear", common.title() if tax_genus_l else "Bear (Ursidae)", sci_name, False, False)
    if tax_family_l == "leporidae":
        return ("hare", common.title() if tax_genus_l else "Hare / Rabbit", sci_name, False, False)
    if tax_genus_l in {"vulpes", "urocyon", "cerdocyon"}:
        return ("fox", common.title(), sci_name, False, False)
    if tax_order_l == "primates":
        return ("monkey", common.title() if common else "Primate", sci_name, False, False)
    if tax_genus_l in {"antilope", "gazella", "tragelaphus", "kobus"}:
        return ("impala", common.title(), sci_name, False, False)
    if tax_class_l == "aves" and common_l and "aves" not in common_l:
        return ("bird", common.title(), sci_name, False, False)

    # Overly broad rollups must abstain rather than guessing an unverified species
    is_vague = (
        common_l in _SPECIESNET_VAGUE_TAXONOMIES
        or not tax_genus_l
        or common_l.endswith(" class")
        or common_l.endswith(" order")
        or common_l.endswith(" family")
    )
    if is_vague:
        return (
            _slugify_species_code(common_l or tax_family_l or "unknown"),
            common.title() if common else "Unresolved Taxon",
            sci_name,
            False,
            True,
        )

    return (
        _slugify_species_code(common_l),
        common.title(),
        sci_name,
        False,
        False,
    )


class SpeciesNetCropClassifier:
    """Stage 2 taxonomic wildlife classifier backed by Google SpeciesNet v4.0.2a (2,498 labels)."""

    def __init__(
        self,
        *,
        model_id: str = SPECIESNET_MODEL_ID,
        min_confidence: float | None = None,
        confident_threshold: float = 0.50,
    ) -> None:
        self.model_id = model_id
        self.min_confidence = min_confidence if min_confidence is not None else settings.min_species_confidence
        self.confident_threshold = confident_threshold
        self._lock = threading.Lock()
        self._model: Any = None
        self._labels_raw: list[str] = []
        self._mapped_labels: list[tuple[str, str, str, bool, bool]] = []
        self._load_error: str | None = None
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _model_paths(self) -> tuple[Path, Path]:
        base = Path(settings.speciesnet_dir)
        return base / settings.speciesnet_model_filename, base / settings.speciesnet_labels_filename

    def load_model(self) -> None:
        self.load()

    def load(self) -> None:
        """Load SpeciesNet Torch FX GraphModule and 2,498-taxon label file once per process."""
        if self._loaded and self._model is not None:
            return
        with self._lock:
            if self._loaded and self._model is not None:
                return
            weights_path, labels_path = self._model_paths()
            if not weights_path.exists() or not labels_path.exists():
                self._load_error = (
                    f"SpeciesNet artifacts missing at {weights_path} / {labels_path}. "
                    "Ensure SpeciesNet v4.0.2a weights and labels are present in backend/artifacts/speciesnet/."
                )
                raise SpeciesClassifierUnavailableError(self._load_error)

            try:
                import numpy as np  # noqa: F401
                import onnx2torch  # noqa: F401
                import torch

                raw_labels = [
                    line.strip()
                    for line in labels_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                if not raw_labels:
                    raise ValueError(f"Empty SpeciesNet labels file: {labels_path}")

                model = torch.load(str(weights_path), weights_only=False, map_location="cpu")
                model.eval()
            except Exception as exc:
                self._load_error = f"Failed to initialize Google SpeciesNet v4.0.2a: {exc}"
                raise SpeciesClassifierUnavailableError(self._load_error) from exc

            self._model = model
            self._labels_raw = raw_labels
            self._mapped_labels = [_map_speciesnet_taxonomy(line) for line in raw_labels]
            self._load_error = None
            self._loaded = True
            logger.info("Loaded SpeciesNet Stage 2 classifier (%d taxonomic labels).", len(raw_labels))

    def check_image_domain(
        self,
        full_image: Image.Image,
        *,
        quality: ImageQualityReport,
    ) -> tuple[bool, float]:
        """Use calibrated HSV/edge illustration analysis for full-frame artwork detection."""
        del full_image
        return quality.is_illustration_heuristic, quality.illustration_confidence_hint

    def classify_crop(
        self,
        crop_image: Image.Image,
        *,
        quality: ImageQualityReport,
        stage1_hint_label: str | None = None,
        stage1_confidence: float | None = None,
    ) -> SpeciesClassificationResult:
        """Classify an animal crop across SpeciesNet's 2,498 taxonomic labels."""
        del stage1_hint_label, stage1_confidence
        if quality.is_empty_or_uniform:
            return SpeciesClassificationResult(
                species_code="unknown",
                display_label=UNKNOWN_SPECIES_LABEL,
                scientific_name=None,
                confidence=0.0,
                identification_status="unknown_insufficient_evidence",
                top_candidates=[],
                is_illustration=quality.is_illustration_heuristic,
                illustration_confidence=quality.illustration_confidence_hint,
                uncertainty_reason="Crop lacks sufficient visual texture (uniform or blank region).",
                model_name=self.model_id,
                model_version="speciesnet_v4_0_2a",
            )

        self.load()
        import numpy as np
        import torch

        resized = crop_image.convert("RGB").resize((SPECIESNET_IMG_SIZE, SPECIESNET_IMG_SIZE), Image.Resampling.BILINEAR)
        tensor_input = torch.from_numpy((np.asarray(resized, dtype=np.float32) / 255.0)).unsqueeze(0)

        with torch.inference_mode():
            logits = self._model(tensor_input)
            probs = torch.softmax(logits, dim=-1)[0].cpu().numpy()

        blank_prob = 0.0
        human_prob = 0.0
        vehicle_prob = 0.0
        aggregated: dict[str, tuple[float, str, str, bool]] = {}

        top_indices = np.argsort(-probs)[:25]
        for idx in top_indices:
            p = float(probs[int(idx)])
            code, display_name, sci_name, is_non_animal, is_vague = self._mapped_labels[int(idx)]
            if code == "__blank__":
                blank_prob += p
                continue
            if code == "__human__":
                human_prob += p
                continue
            if code == "__vehicle__":
                vehicle_prob += p
                continue
            if code in aggregated:
                prev_p, prev_disp, prev_sci, prev_vague = aggregated[code]
                aggregated[code] = (prev_p + p, prev_disp, prev_sci, prev_vague and is_vague)
            else:
                aggregated[code] = (p, display_name, sci_name, is_vague)

        ranked = sorted(aggregated.items(), key=lambda kv: kv[1][0], reverse=True)
        top_candidates = [
            SpeciesCandidateScore(
                species_code=code,
                display_name=vals[1],
                scientific_name=vals[2],
                confidence=round(float(vals[0]), 4),
            )
            for code, vals in ranked[:3]
            if vals[0] >= 0.02
        ]

        non_animal_prob = human_prob + vehicle_prob
        best_prob = float(ranked[0][1][0]) if ranked else 0.0
        if non_animal_prob >= 0.55 and non_animal_prob > best_prob:
            non_code = "__human__" if human_prob >= vehicle_prob else "__vehicle__"
            non_disp = "Human" if non_code == "__human__" else "Vehicle"
            return SpeciesClassificationResult(
                species_code=non_code,
                display_label=non_disp,
                scientific_name="Homo sapiens" if non_code == "__human__" else "Vehicle",
                confidence=round(float(max(human_prob, vehicle_prob)), 4),
                identification_status="non_animal_filtered",
                top_candidates=top_candidates,
                is_illustration=quality.is_illustration_heuristic,
                illustration_confidence=quality.illustration_confidence_hint,
                uncertainty_reason=f"Stage 2 confirmed crop depicts {non_disp.lower()} rather than wildlife.",
                model_name=self.model_id,
                model_version="speciesnet_v4_0_2a",
            )

        best_code, (best_prob, best_disp, best_sci, best_is_vague) = ranked[0] if ranked else (
            "unknown", (0.0, UNKNOWN_SPECIES_LABEL, "", True)
        )
        second_prob = float(ranked[1][1][0]) if len(ranked) > 1 else 0.0
        margin = best_prob - second_prob

        crop_quality = analyze_image_quality(pil_image=crop_image)
        effective_min_conf = self.min_confidence
        uncertainty_reasons: list[str] = []
        if quality.lighting_label == "low_light":
            uncertainty_reasons.append("low-light roadside visibility reduces species certainty")
            effective_min_conf = max(effective_min_conf, 0.36)
        if crop_quality.blur_label == "severely_blurry" or quality.blur_label == "severely_blurry":
            uncertainty_reasons.append("motion blur degrades diagnostic coat/horn features")
            effective_min_conf = max(effective_min_conf, 0.40)

        if (
            blank_prob >= 0.65
            or not ranked
            or best_is_vague
            or best_prob < effective_min_conf
        ):
            if blank_prob >= 0.65:
                uncertainty_reasons.append(f"SpeciesNet indicated blank/background ({blank_prob:.2f})")
            elif best_is_vague:
                uncertainty_reasons.append(f"taxonomy only resolved to broad group '{best_disp}' ({best_prob:.2f})")
            else:
                uncertainty_reasons.append(
                    f"top species confidence ({best_prob:.2f}) below calibrated threshold ({effective_min_conf:.2f})"
                )
            return SpeciesClassificationResult(
                species_code="unknown",
                display_label=UNKNOWN_SPECIES_LABEL,
                scientific_name=None,
                confidence=round(float(best_prob), 4),
                identification_status="unknown_insufficient_evidence",
                top_candidates=top_candidates,
                is_illustration=quality.is_illustration_heuristic,
                illustration_confidence=quality.illustration_confidence_hint,
                uncertainty_reason="; ".join(uncertainty_reasons),
                model_name=self.model_id,
                model_version="speciesnet_v4_0_2a",
            )

        is_uncertain = (
            best_prob < self.confident_threshold
            or margin < 0.08
            or crop_quality.blur_label == "severely_blurry"
            or quality.blur_label == "severely_blurry"
            or quality.edge_clipped
            or quality.is_illustration_heuristic
        )
        if is_uncertain:
            if margin < 0.08 and len(ranked) > 1:
                uncertainty_reasons.append(
                    f"close runner-up taxon: {ranked[1][1][1]} ({second_prob:.2f})"
                )
            if quality.edge_clipped:
                uncertainty_reasons.append("partial animal cropped at frame border")
            if quality.is_illustration_heuristic:
                uncertainty_reasons.append("artwork/illustration visual signature detected")
            status_label = "uncertain_needs_review"
            reason_str = "; ".join(uncertainty_reasons) if uncertainty_reasons else (
                f"Moderate species confidence ({best_prob:.2f}); operator verification recommended."
            )
        else:
            status_label = "identified"
            reason_str = None

        display_label = f"{best_disp} ({best_sci})" if best_sci and best_sci.lower() != best_disp.lower() else best_disp
        return SpeciesClassificationResult(
            species_code=best_code,
            display_label=display_label,
            scientific_name=best_sci or None,
            confidence=round(float(best_prob), 4),
            identification_status=status_label,
            top_candidates=top_candidates,
            is_illustration=quality.is_illustration_heuristic,
            illustration_confidence=quality.illustration_confidence_hint,
            uncertainty_reason=reason_str,
            model_name=self.model_id,
            model_version="speciesnet_v4_0_2a",
        )


bioclip_species_classifier = BioClipSpeciesClassifier()
speciesnet_species_classifier = SpeciesNetCropClassifier()


def get_default_species_classifier() -> BaseSpeciesClassifier:
    """Return the configured Stage 2 wildlife classifier backend."""
    backend = (settings.species_classifier_backend or "speciesnet").strip().lower()
    if backend == "bioclip":
        return bioclip_species_classifier
    return speciesnet_species_classifier

