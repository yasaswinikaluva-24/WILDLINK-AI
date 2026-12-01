"""Feature engineering for WILDLINK AI wildlife road-collision risk estimation.

Transforms road segment attributes, historical incident counts, recent/active
detections, and environmental context into a consistent tabular feature vector
while explicitly tracking missing or defaulted inputs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np

NUMERIC_FEATURES: list[str] = [
    "speed_limit_kmh",
    "segment_length_km",
    "historical_incident_count",
    "baseline_risk_ordinal",
    "recent_detection_count",
    "species_hazard_weight",
    "animal_count",
    "visibility_meters",
    "is_low_light",
    "is_weekend",
]

CATEGORICAL_FEATURES: list[str] = [
    "habitat_type",
    "weather_condition",
    "time_of_day",
    "traffic_volume_level",
    "species_group",
]

ALL_FEATURE_COLUMNS: list[str] = NUMERIC_FEATURES + CATEGORICAL_FEATURES
NUMERIC_INDICES: list[int] = list(range(len(NUMERIC_FEATURES)))
CATEGORICAL_INDICES: list[int] = list(
    range(len(NUMERIC_FEATURES), len(ALL_FEATURE_COLUMNS))
)

BASELINE_RISK_ORDINAL: dict[str, int] = {
    "low": 1,
    "medium": 2,
    "moderate": 2,
    "high": 3,
    "critical": 4,
}

SPECIES_HAZARD_MAP: dict[str, tuple[float, str]] = {
    "elephant": (0.95, "large_wildlife"),
    "gaur": (0.90, "large_wildlife"),
    "bear": (0.85, "large_wildlife"),
    "tiger": (0.85, "large_wildlife"),
    "leopard": (0.80, "large_wildlife"),
    "moose": (0.90, "large_wildlife"),
    "elk": (0.82, "large_wildlife"),
    "sambar": (0.75, "medium_wildlife"),
    "spotted_deer": (0.70, "medium_wildlife"),
    "deer": (0.70, "medium_wildlife"),
    "wild_boar": (0.68, "medium_wildlife"),
    "boar": (0.68, "medium_wildlife"),
    "cattle": (0.65, "medium_wildlife"),
    "jackal": (0.42, "small_wildlife"),
    "fox": (0.38, "small_wildlife"),
    "monkey": (0.35, "small_wildlife"),
    "peacock": (0.30, "small_wildlife"),
    "hare": (0.25, "small_wildlife"),
    # Global regional wildlife species (map into model-compatible wildlife size categories)
    "giraffe": (0.88, "large_wildlife"),
    "rhino": (0.94, "large_wildlife"),
    "hippopotamus": (0.92, "large_wildlife"),
    "wolf": (0.62, "medium_wildlife"),
    "cape_buffalo": (0.88, "large_wildlife"),
    "bison": (0.90, "large_wildlife"),
    "lion": (0.84, "large_wildlife"),
    "jaguar": (0.84, "large_wildlife"),
    "tapir": (0.79, "large_wildlife"),
    "cougar": (0.74, "large_wildlife"),
    "reindeer": (0.76, "large_wildlife"),
    "red_deer": (0.72, "large_wildlife"),
    "zebra": (0.72, "large_wildlife"),
    "nilgai": (0.72, "large_wildlife"),
    "horse": (0.75, "large_wildlife"),
    "kangaroo": (0.70, "medium_wildlife"),
    "guanaco": (0.66, "medium_wildlife"),
    "impala": (0.60, "medium_wildlife"),
    "roe_deer": (0.58, "medium_wildlife"),
    "emu": (0.55, "medium_wildlife"),
    "wombat": (0.54, "medium_wildlife"),
    "giant_anteater": (0.52, "medium_wildlife"),
    "wallaby": (0.52, "medium_wildlife"),
    "sheep": (0.50, "medium_wildlife"),
    "capybara": (0.48, "medium_wildlife"),
    "koala": (0.45, "small_wildlife"),
    "dog": (0.40, "small_wildlife"),
    "badger": (0.38, "small_wildlife"),
    "cat": (0.25, "small_wildlife"),
    "bird": (0.20, "small_wildlife"),
    "none_reported": (0.10, "none_reported"),
}

DEFAULT_VISIBILITY_BY_WEATHER_AND_LIGHT: dict[tuple[str, str], int] = {
    ("fog", "night"): 50,
    ("fog", "dusk"): 75,
    ("fog", "dawn"): 80,
    ("fog", "day"): 120,
    ("storm", "night"): 80,
    ("storm", "dusk"): 110,
    ("storm", "dawn"): 120,
    ("storm", "day"): 180,
    ("rain", "night"): 140,
    ("rain", "dusk"): 180,
    ("rain", "dawn"): 200,
    ("rain", "day"): 350,
    ("clear", "night"): 220,
    ("clear", "dusk"): 300,
    ("clear", "dawn"): 320,
    ("clear", "day"): 800,
}


@dataclass(frozen=True)
class BuiltFeatures:
    """Structured feature dictionary plus missing/defaulted input diagnostics."""

    features: dict[str, float | int | str]
    missing_or_defaulted_inputs: list[str]
    species_normalized: str


def haversine_km(start_lat: float, start_lng: float, end_lat: float, end_lng: float) -> float:
    """Compute approximate great-circle segment length in kilometers."""
    earth_radius_km = 6371.0
    lat1, lng1, lat2, lng2 = map(math.radians, [start_lat, start_lng, end_lat, end_lng])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    )
    distance = 2 * earth_radius_km * math.asin(math.sqrt(min(1.0, a)))
    return round(max(distance, 0.1), 3)


def derive_time_of_day(observed_at: datetime | None) -> str | None:
    """Map timestamp hour into a coarse wildlife activity lighting window."""
    if observed_at is None:
        return None
    hour = observed_at.hour
    if 5 <= hour < 8:
        return "dawn"
    if 8 <= hour < 17:
        return "day"
    if 17 <= hour < 20:
        return "dusk"
    return "night"


def normalize_species_and_weight(species: str | None) -> tuple[str, float, str, bool]:
    """Return (normalized_species, hazard_weight, species_group, was_unknown_or_missing)."""
    if not species or not species.strip():
        return "none_reported", 0.10, "none_reported", True

    normalized = species.strip().lower().replace(" ", "_")
    if normalized in SPECIES_HAZARD_MAP:
        weight, group = SPECIES_HAZARD_MAP[normalized]
        return normalized, weight, group, normalized == "none_reported"

    return normalized, 0.55, "other_wildlife", True


def estimate_default_visibility(weather_condition: str, time_of_day: str) -> int:
    """Estimate conservative visibility in meters when sensor/manual visibility is omitted."""
    return DEFAULT_VISIBILITY_BY_WEATHER_AND_LIGHT.get(
        (weather_condition, time_of_day), 250
    )


def _get_attr(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def build_feature_record(
    road_segment: Any,
    *,
    recent_detection_count: int = 0,
    weather_condition: str | None = None,
    time_of_day: str | None = None,
    visibility_meters: int | None = None,
    traffic_volume_level: str | None = None,
    species: str | None = None,
    animal_count: int | None = None,
    observed_at: datetime | None = None,
) -> BuiltFeatures:
    """Build a complete model feature record from segment, historical, and contextual inputs."""
    missing_notes: list[str] = []

    speed_limit = int(_get_attr(road_segment, "speed_limit_kmh", 60) or 60)
    habitat_type = str(_get_attr(road_segment, "habitat_type", "forest_corridor") or "forest_corridor")
    baseline_raw = str(_get_attr(road_segment, "baseline_risk_level", "low") or "low").lower()
    baseline_ordinal = BASELINE_RISK_ORDINAL.get(baseline_raw, 2)
    historical_count = max(0, int(_get_attr(road_segment, "historical_incident_count", 0) or 0))

    start_lat = _get_attr(road_segment, "start_lat")
    start_lng = _get_attr(road_segment, "start_lng")
    end_lat = _get_attr(road_segment, "end_lat")
    end_lng = _get_attr(road_segment, "end_lng")
    if None not in (start_lat, start_lng, end_lat, end_lng):
        segment_length_km = haversine_km(
            float(start_lat), float(start_lng), float(end_lat), float(end_lng)
        )
    else:
        segment_length_km = float(_get_attr(road_segment, "segment_length_km", 2.0) or 2.0)
        missing_notes.append("segment_coordinates_missing_defaulted_length_2km")

    if weather_condition is None or weather_condition == "unknown":
        weather_clean = "clear"
        missing_notes.append("weather_condition_defaulted_to_clear")
    else:
        weather_clean = weather_condition.lower()

    if time_of_day is None or time_of_day == "unknown":
        derived_time = derive_time_of_day(observed_at)
        if derived_time is not None:
            time_clean = derived_time
            missing_notes.append(f"time_of_day_derived_from_timestamp_{derived_time}")
        else:
            time_clean = "dusk"
            missing_notes.append("time_of_day_missing_defaulted_to_dusk")
    else:
        time_clean = time_of_day.lower()

    if visibility_meters is None:
        visibility_clean = estimate_default_visibility(weather_clean, time_clean)
        missing_notes.append(f"visibility_meters_estimated_{visibility_clean}m")
    else:
        visibility_clean = max(0, int(visibility_meters))

    if traffic_volume_level is None or traffic_volume_level == "unknown":
        traffic_clean = "moderate"
        missing_notes.append("traffic_volume_level_defaulted_to_moderate")
    else:
        traffic_clean = traffic_volume_level.lower()

    species_norm, species_weight, species_group, species_uncertain = normalize_species_and_weight(
        species
    )
    if species is None:
        missing_notes.append("species_not_provided_using_baseline_none_reported")
    elif species_uncertain and species_norm != "none_reported":
        missing_notes.append(f"species_unlisted_using_moderate_hazard_weight_{species_norm}")

    if animal_count is None:
        animal_count_clean = 0 if species_norm == "none_reported" else 1
        if species is not None:
            missing_notes.append("animal_count_defaulted_to_1")
    else:
        animal_count_clean = max(0, int(animal_count))

    is_low_light = 1 if time_clean in {"dawn", "dusk", "night"} else 0
    is_weekend = 1 if (observed_at is not None and observed_at.weekday() >= 5) else 0

    features: dict[str, float | int | str] = {
        "speed_limit_kmh": speed_limit,
        "segment_length_km": segment_length_km,
        "historical_incident_count": historical_count,
        "baseline_risk_ordinal": baseline_ordinal,
        "recent_detection_count": max(0, int(recent_detection_count)),
        "species_hazard_weight": species_weight,
        "animal_count": animal_count_clean,
        "visibility_meters": visibility_clean,
        "is_low_light": is_low_light,
        "is_weekend": is_weekend,
        "habitat_type": habitat_type,
        "weather_condition": weather_clean,
        "time_of_day": time_clean,
        "traffic_volume_level": traffic_clean,
        "species_group": species_group,
    }

    return BuiltFeatures(
        features=features,
        missing_or_defaulted_inputs=missing_notes,
        species_normalized=species_norm,
    )


def features_to_matrix(records: list[dict[str, float | int | str]]) -> np.ndarray:
    """Convert ordered feature dictionaries into a 2D numpy object matrix."""
    rows = [[record[col] for col in ALL_FEATURE_COLUMNS] for record in records]
    return np.array(rows, dtype=object)


def extract_contributing_factors(
    built: BuiltFeatures,
    feature_importances: dict[str, float] | None = None,
) -> list[str]:
    """Identify human-readable situational drivers behind a risk estimate."""
    f = built.features
    candidates: list[tuple[float, str]] = []

    def _imp(name: str, fallback: float = 0.1) -> float:
        if not feature_importances:
            return fallback
        return float(feature_importances.get(name, fallback))

    if int(f["historical_incident_count"]) >= 12:
        candidates.append(
            (
                _imp("historical_incident_count", 0.25) + 0.30,
                f"high_historical_corridor_incidents ({f['historical_incident_count']})",
            )
        )
    elif int(f["historical_incident_count"]) >= 5:
        candidates.append(
            (
                _imp("historical_incident_count", 0.15) + 0.10,
                f"moderate_historical_corridor_incidents ({f['historical_incident_count']})",
            )
        )

    if int(f["baseline_risk_ordinal"]) >= 3:
        candidates.append(
            (
                _imp("baseline_risk_ordinal", 0.20) + 0.20,
                "high_baseline_corridor_risk_zone",
            )
        )

    if float(f["species_hazard_weight"]) >= 0.75:
        candidates.append(
            (
                _imp("species_hazard_weight", 0.25) + 0.28,
                f"high_impact_species_present ({built.species_normalized})",
            )
        )
    elif float(f["species_hazard_weight"]) >= 0.55 and int(f["animal_count"]) >= 1:
        candidates.append(
            (
                _imp("species_hazard_weight", 0.15) + 0.15,
                f"wildlife_sighting_reported ({built.species_normalized}, count={f['animal_count']})",
            )
        )

    if int(f["animal_count"]) >= 3:
        candidates.append(
            (
                _imp("animal_count", 0.15) + 0.18,
                f"group_or_herd_movement (count={f['animal_count']})",
            )
        )

    if int(f["visibility_meters"]) <= 120:
        candidates.append(
            (
                _imp("visibility_meters", 0.20) + 0.26,
                f"severely_reduced_visibility ({f['visibility_meters']}m)",
            )
        )
    elif int(f["visibility_meters"]) <= 250:
        candidates.append(
            (
                _imp("visibility_meters", 0.12) + 0.12,
                f"reduced_visibility ({f['visibility_meters']}m)",
            )
        )

    if f["weather_condition"] in {"fog", "storm", "rain"}:
        candidates.append(
            (
                _imp("weather_condition", 0.12) + 0.15,
                f"adverse_weather ({f['weather_condition']})",
            )
        )

    if int(f["is_low_light"]) == 1:
        candidates.append(
            (
                _imp("is_low_light", 0.12) + 0.14,
                f"low_light_wildlife_activity_window ({f['time_of_day']})",
            )
        )

    if int(f["speed_limit_kmh"]) >= 65:
        candidates.append(
            (
                _imp("speed_limit_kmh", 0.10) + 0.12,
                f"elevated_speed_limit ({f['speed_limit_kmh']} km/h)",
            )
        )

    if int(f["recent_detection_count"]) >= 2:
        candidates.append(
            (
                _imp("recent_detection_count", 0.12) + 0.16,
                f"recent_segment_activity ({f['recent_detection_count']} detections)",
            )
        )

    if f["traffic_volume_level"] == "high":
        candidates.append(
            (
                _imp("traffic_volume_level", 0.10) + 0.12,
                "high_traffic_volume",
            )
        )

    if not candidates:
        candidates.append((0.1, "baseline_corridor_monitoring_conditions"))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [label for _, label in candidates[:5]]
