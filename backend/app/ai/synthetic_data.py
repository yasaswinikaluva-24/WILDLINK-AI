"""Synthetic development dataset generator for Module 2 risk estimation.

IMPORTANT:
This module generates clearly labelled SYNTHETIC development data ONLY.
It does NOT represent verified real-world wildlife-road collision records.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np

from app.ai.feature_builder import ALL_FEATURE_COLUMNS, SPECIES_HAZARD_MAP, estimate_default_visibility

SYNTHETIC_DATASET_LABEL = "SYNTHETIC_DEVELOPMENT_DATASET"
SYNTHETIC_DATA_SOURCE = "synthetic_dev_risk_dataset_v1"

HABITAT_TYPES = [
    "dense_woodland",
    "tropical_dry_deciduous",
    "riparian_grassland",
    "forest_corridor",
    "scrub_savanna",
]
WEATHER_CONDITIONS = ["clear", "rain", "fog", "storm"]
TIMES_OF_DAY = ["dawn", "day", "dusk", "night"]
TRAFFIC_LEVELS = ["low", "moderate", "high"]
SPECIES_CHOICES = [
    "none_reported",
    "elephant",
    "spotted_deer",
    "sambar",
    "wild_boar",
    "gaur",
    "leopard",
    "monkey",
    "peacock",
]


def _score_to_category(score: float) -> str:
    if score >= 0.80:
        return "Critical"
    if score >= 0.55:
        return "High"
    if score >= 0.30:
        return "Moderate"
    return "Low"


def generate_synthetic_risk_rows(
    n_samples: int = 600,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Generate deterministic synthetic rows aligned with feature_builder schema."""
    rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []

    for _ in range(n_samples):
        habitat = str(rng.choice(HABITAT_TYPES, p=[0.24, 0.24, 0.20, 0.18, 0.14]))
        baseline_ordinal = int(rng.choice([1, 2, 3, 4], p=[0.22, 0.30, 0.28, 0.20]))
        speed_limit = int(rng.choice([40, 50, 60, 70, 80], p=[0.18, 0.24, 0.28, 0.18, 0.12]))
        segment_length_km = round(float(rng.uniform(1.0, 6.5)), 2)

        hist_lambda = {1: 2.0, 2: 6.5, 3: 13.0, 4: 21.0}[baseline_ordinal]
        historical_incidents = int(rng.poisson(hist_lambda))

        recent_detections = int(rng.poisson(1.2 if baseline_ordinal >= 3 else 0.5))
        weather = str(rng.choice(WEATHER_CONDITIONS, p=[0.48, 0.22, 0.18, 0.12]))
        time_of_day = str(rng.choice(TIMES_OF_DAY, p=[0.20, 0.28, 0.26, 0.26]))
        traffic = str(rng.choice(TRAFFIC_LEVELS, p=[0.25, 0.45, 0.30]))
        is_low_light = 1 if time_of_day in {"dawn", "dusk", "night"} else 0
        is_weekend = int(rng.choice([0, 1], p=[0.70, 0.30]))

        base_vis = estimate_default_visibility(weather, time_of_day)
        visibility_meters = int(np.clip(base_vis + rng.normal(0, base_vis * 0.22), 25, 1200))

        species = str(
            rng.choice(
                SPECIES_CHOICES,
                p=[0.24, 0.14, 0.16, 0.10, 0.10, 0.07, 0.06, 0.07, 0.06],
            )
        )
        species_weight, species_group = SPECIES_HAZARD_MAP[species]
        animal_count = 0 if species == "none_reported" else int(rng.integers(1, 7))

        # Domain-informed synthetic risk score (for dev experimentation only)
        latent = (
            0.05
            + 0.085 * (baseline_ordinal - 1)
            + 0.16 * min(historical_incidents / 25.0, 1.0)
            + 0.18 * species_weight
            + 0.06 * min(animal_count / 5.0, 1.0)
            + 0.09 * min(recent_detections / 4.0, 1.0)
            + 0.10 * ((speed_limit - 40) / 40.0)
            + (0.11 if visibility_meters <= 100 else (0.06 if visibility_meters <= 220 else 0.0))
            + (0.09 if weather in {"fog", "storm"} else (0.04 if weather == "rain" else 0.0))
            + (0.08 if is_low_light else 0.0)
            + (0.07 if traffic == "high" else (0.03 if traffic == "moderate" else 0.0))
            + (0.04 if habitat in {"dense_woodland", "tropical_dry_deciduous"} else 0.0)
            + float(rng.normal(0.0, 0.04))
        )
        latent_clipped = float(np.clip(latent, 0.02, 0.98))
        risk_category = _score_to_category(latent_clipped)

        rows.append(
            {
                "speed_limit_kmh": speed_limit,
                "segment_length_km": segment_length_km,
                "historical_incident_count": historical_incidents,
                "baseline_risk_ordinal": baseline_ordinal,
                "recent_detection_count": recent_detections,
                "species_hazard_weight": species_weight,
                "animal_count": animal_count,
                "visibility_meters": visibility_meters,
                "is_low_light": is_low_light,
                "is_weekend": is_weekend,
                "habitat_type": habitat,
                "weather_condition": weather,
                "time_of_day": time_of_day,
                "traffic_volume_level": traffic,
                "species_group": species_group,
                "risk_category": risk_category,
                "is_synthetic": True,
                "data_source": SYNTHETIC_DATA_SOURCE,
            }
        )

    return rows


def write_synthetic_risk_dataset(
    csv_path: Path,
    n_samples: int = 600,
    seed: int = 42,
) -> Path:
    """Write synthetic development CSV and companion metadata file."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    rows = generate_synthetic_risk_rows(n_samples=n_samples, seed=seed)
    fieldnames = ALL_FEATURE_COLUMNS + ["risk_category", "is_synthetic", "data_source"]

    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    metadata_path = csv_path.with_suffix(".metadata.json")
    class_counts: dict[str, int] = {}
    for row in rows:
        label = str(row["risk_category"])
        class_counts[label] = class_counts.get(label, 0) + 1

    metadata = {
        "dataset_label": SYNTHETIC_DATASET_LABEL,
        "data_source": SYNTHETIC_DATA_SOURCE,
        "is_synthetic": True,
        "n_samples": len(rows),
        "seed": seed,
        "class_distribution": class_counts,
        "warning": (
            "SYNTHETIC DEVELOPMENT DATASET ONLY. Do not treat rows or evaluation "
            "metrics derived from this file as verified historical wildlife-collision data."
        ),
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return csv_path
