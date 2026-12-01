"""Deterministic image quality, blur, low-light, partial-visibility, and illustration analysis."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


def _compute_gray_blur_and_saturation(
    rgb: np.ndarray,
) -> tuple[np.ndarray, float, np.ndarray]:
    """Compute grayscale array, Laplacian focus score, and HSV saturation channel.

    Uses OpenCV lazily when available; falls back to pure-NumPy math in
    lightweight API-only environments where opencv is omitted.
    """
    try:
        import cv2  # type: ignore[import-not-found]

        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        sat = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[:, :, 1]
        return gray, blur_score, sat
    except ImportError:
        rgb_f = rgb.astype(np.float64)
        gray = np.clip(
            np.rint(0.299 * rgb_f[:, :, 0] + 0.587 * rgb_f[:, :, 1] + 0.114 * rgb_f[:, :, 2]),
            0,
            255,
        ).astype(np.uint8)
        gray_f = gray.astype(np.float64)
        if gray_f.shape[0] >= 3 and gray_f.shape[1] >= 3:
            lap = (
                gray_f[:-2, 1:-1]
                + gray_f[2:, 1:-1]
                + gray_f[1:-1, :-2]
                + gray_f[1:-1, 2:]
                - 4.0 * gray_f[1:-1, 1:-1]
            )
            blur_score = float(lap.var())
        else:
            blur_score = 0.0
        cmax = rgb_f.max(axis=2)
        cmin = rgb_f.min(axis=2)
        sat = np.where(cmax > 0, ((cmax - cmin) / np.maximum(cmax, 1e-6)) * 255.0, 0.0)
        return gray, blur_score, sat.astype(np.uint8)


@dataclass(frozen=True)
class ImageQualityReport:
    """Visual quality and domain diagnostics for a full image or animal crop."""

    width: int
    height: int
    blur_score: float
    blur_label: str  # sharp | moderate_blur | severely_blurry
    brightness_mean: float
    lighting_label: str  # low_light | normal | bright
    contrast_std: float
    is_empty_or_uniform: bool
    is_illustration_heuristic: bool
    illustration_confidence_hint: float
    edge_clipped: bool
    crop_area_ratio: float
    quality_warnings: list[str]


def analyze_image_quality(
    image_path: Path | None = None,
    *,
    pil_image: Image.Image | None = None,
    bbox: list[float] | None = None,
    full_size: tuple[int, int] | None = None,
) -> ImageQualityReport:
    """Inspect sharpness, lighting, uniformity, edge-clipping, and illustration signals."""
    if pil_image is None:
        if image_path is None:
            raise ValueError("Either image_path or pil_image must be provided.")
        with Image.open(image_path) as opened:
            pil_image = opened.convert("RGB")

    rgb = np.asarray(pil_image.convert("RGB"))
    height, width = int(rgb.shape[0]), int(rgb.shape[1])
    gray, blur_score, sat_channel = _compute_gray_blur_and_saturation(rgb)

    brightness_mean = float(gray.mean())
    contrast_std = float(gray.std())

    if blur_score < 28.0:
        blur_label = "severely_blurry"
    elif blur_score < 85.0:
        blur_label = "moderate_blur"
    else:
        blur_label = "sharp"

    if brightness_mean < 52.0:
        lighting_label = "low_light"
    elif brightness_mean > 215.0:
        lighting_label = "bright"
    else:
        lighting_label = "normal"

    is_empty_or_uniform = contrast_std < 8.0 and blur_score < 8.0

    # Heuristic signal for flat digital illustrations / cartoons vs natural sensor noise:
    # Real camera photos carry continuous luminance micro-gradients; vector/flat illustrations
    # tend to have high exact-pixel-gradient-zero fraction AND vivid/high-saturation uniform fills.
    dx = np.abs(np.diff(gray.astype(np.int16), axis=1))
    dy = np.abs(np.diff(gray.astype(np.int16), axis=0))
    flat_ratio = float((np.mean(dx == 0) + np.mean(dy == 0)) / 2.0)
    dark_bg_ratio = float(np.mean(np.all(rgb < 18, axis=2)))
    non_black_flat_ratio = max(0.0, flat_ratio - dark_bg_ratio * 0.90)
    high_sat_ratio = float(np.mean(sat_channel > 170))
    # Pure white/uniform studio canvas ratio (very common in clip-art / drawings)
    white_bg_ratio = float(np.mean(np.all(rgb > 246, axis=2)))
    illustration_hint = min(
        1.0,
        max(
            0.0,
            (0.55 if non_black_flat_ratio > 0.42 else 0.0)
            + (0.30 if white_bg_ratio > 0.35 and non_black_flat_ratio > 0.25 else 0.0)
            + (0.20 if high_sat_ratio > 0.35 and non_black_flat_ratio > 0.30 else 0.0),
        ),
    )
    is_illustration_heuristic = illustration_hint >= 0.65

    edge_clipped = False
    crop_area_ratio = 1.0
    if bbox is not None and full_size is not None and len(bbox) == 4:
        full_w, full_h = full_size
        x1, y1, x2, y2 = bbox
        margin_x = max(2.0, full_w * 0.008)
        margin_y = max(2.0, full_h * 0.008)
        edge_clipped = (
            x1 <= margin_x
            or y1 <= margin_y
            or x2 >= (full_w - margin_x)
            or y2 >= (full_h - margin_y)
        )
        total_area = max(1.0, float(full_w * full_h))
        box_area = max(1.0, float(max(0.0, x2 - x1) * max(0.0, y2 - y1)))
        crop_area_ratio = min(1.0, box_area / total_area)

    warnings: list[str] = []
    if is_empty_or_uniform:
        warnings.append("Uniform or near-empty frame with minimal visual texture.")
    if blur_label == "severely_blurry":
        warnings.append("Image or crop shows severe motion blur / low sharpness; species confidence reduced.")
    elif blur_label == "moderate_blur":
        warnings.append("Moderate blur detected; verify species visually.")
    if lighting_label == "low_light":
        warnings.append("Low-light / night exposure detected; nocturnal markings may be obscured.")
    if edge_clipped:
        warnings.append("Animal extends to image border (partial body visibility).")
    if crop_area_ratio < 0.025:
        warnings.append("Very small or distant animal crop (<2.5% frame area); species identification limited.")
    if is_illustration_heuristic:
        warnings.append("Flat color gradients suggest digital illustration or artwork rather than a field photo.")

    return ImageQualityReport(
        width=width,
        height=height,
        blur_score=round(blur_score, 2),
        blur_label=blur_label,
        brightness_mean=round(brightness_mean, 2),
        lighting_label=lighting_label,
        contrast_std=round(contrast_std, 2),
        is_empty_or_uniform=is_empty_or_uniform,
        is_illustration_heuristic=is_illustration_heuristic,
        illustration_confidence_hint=round(illustration_hint, 3),
        edge_clipped=edge_clipped,
        crop_area_ratio=round(crop_area_ratio, 4),
        quality_warnings=warnings,
    )


def crop_region_with_padding(
    pil_image: Image.Image,
    bbox: list[float],
    *,
    pad_ratio: float = 0.08,
) -> Image.Image:
    """Safely extract an animal crop with small contextual padding, clamped to image bounds."""
    w, h = pil_image.size
    x1, y1, x2, y2 = bbox
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)
    pad_x = bw * pad_ratio
    pad_y = bh * pad_ratio
    cx1 = max(0, int(round(x1 - pad_x)))
    cy1 = max(0, int(round(y1 - pad_y)))
    cx2 = min(w, int(round(x2 + pad_x)))
    cy2 = min(h, int(round(y2 + pad_y)))
    if cx2 <= cx1 or cy2 <= cy1:
        return pil_image.copy()
    return pil_image.crop((cx1, cy1, cx2, cy2))


def to_quality_dict(report: ImageQualityReport) -> dict[str, Any]:
    """Serialize ImageQualityReport cleanly into API-safe dictionary."""
    return {
        "blur_score": report.blur_score,
        "blur_label": report.blur_label,
        "brightness_mean": report.brightness_mean,
        "lighting_label": report.lighting_label,
        "is_empty_or_uniform": report.is_empty_or_uniform,
        "is_illustration_heuristic": report.is_illustration_heuristic,
        "edge_clipped": report.edge_clipped,
        "crop_area_ratio": report.crop_area_ratio,
        "quality_warnings": list(report.quality_warnings),
    }
