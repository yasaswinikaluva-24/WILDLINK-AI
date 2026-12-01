"""Scikit-learn collision risk estimation model (training, evaluation, safe I/O, inference).

Baseline Model Selection Rationale:
RandomForestClassifier was selected as the baseline estimator for Module 2 because:
1. It captures non-linear interactions between road speed, habitat type, lighting/weather,
   historical incident density, and species hazard weights without manual interaction terms.
2. It handles mixed numerical and one-hot encoded categorical features reliably on small-to-medium
   tabular datasets with minimal hyperparameter sensitivity.
3. It exposes calibrated-friendly class probability distributions (predict_proba) and global
   feature importances to support transparent contributing-factor reporting.
"""

from __future__ import annotations

import csv
import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from app.ai.feature_builder import (
    ALL_FEATURE_COLUMNS,
    CATEGORICAL_FEATURES,
    CATEGORICAL_INDICES,
    NUMERIC_FEATURES,
    NUMERIC_INDICES,
    BuiltFeatures,
    extract_contributing_factors,
    features_to_matrix,
)
from app.ai.synthetic_data import (
    SYNTHETIC_DATA_SOURCE,
    SYNTHETIC_DATASET_LABEL,
    write_synthetic_risk_dataset,
)

MODEL_VERSION = "rf_risk_v1.0_synthetic"
RISK_CATEGORIES = ["Low", "Moderate", "High", "Critical"]
CATEGORY_SCORE_WEIGHTS: dict[str, float] = {
    "Low": 0.15,
    "Moderate": 0.43,
    "High": 0.70,
    "Critical": 0.93,
}

MODEL_SELECTION_RATIONALE = (
    "RandomForestClassifier chosen for non-linear tabular interaction modeling across "
    "road geometry, weather/visibility, historical incidents, and species hazard weights, "
    "with native probability outputs and feature importances for explainability."
)

BASE_PREDICTION_LIMITATIONS: list[str] = [
    "Estimates relative situational collision risk, NOT a validated prediction of future crashes.",
    "Baseline model is trained on a clearly labelled synthetic development dataset unless replaced by verified historical data.",
    "Accuracy depends on completeness of contextual inputs (weather, visibility, traffic, and recent wildlife sightings).",
]


def _to_float_array(arr: np.ndarray) -> np.ndarray:
    """Top-level picklable converter for numeric slices inside ColumnTransformer."""
    return np.asarray(arr, dtype=float)


def _compute_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _score_to_category(risk_score: float) -> str:
    if risk_score >= 0.80:
        return "Critical"
    if risk_score >= 0.55:
        return "High"
    if risk_score >= 0.30:
        return "Moderate"
    return "Low"


def build_risk_pipeline(random_state: int = 42) -> Pipeline:
    """Create the modular Scikit-learn preprocessing + RandomForestClassifier pipeline."""
    numeric_transformer = Pipeline(
        steps=[
            ("to_float", FunctionTransformer(_to_float_array, validate=False)),
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_transformer = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    preprocessor = ColumnTransformer(
        transformers=[
            ("num", numeric_transformer, NUMERIC_INDICES),
            ("cat", categorical_transformer, CATEGORICAL_INDICES),
        ]
    )
    classifier = RandomForestClassifier(
        n_estimators=150,
        max_depth=10,
        min_samples_leaf=3,
        class_weight="balanced",
        random_state=random_state,
        n_jobs=1,
    )
    return Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            ("classifier", classifier),
        ]
    )


def load_training_dataset(csv_path: Path) -> tuple[np.ndarray, np.ndarray, bool, str]:
    """Load training CSV and verify synthetic/real provenance metadata."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Training dataset not found: {csv_path}")

    records: list[dict[str, Any]] = []
    targets: list[str] = []
    synthetic_flags: set[bool] = set()
    sources: set[str] = set()

    with csv_path.open("r", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            record: dict[str, Any] = {}
            for col in NUMERIC_FEATURES:
                val = row[col]
                record[col] = float(val) if col in {"segment_length_km", "species_hazard_weight"} else int(float(val))
            for col in CATEGORICAL_FEATURES:
                record[col] = str(row[col])
            records.append(record)
            targets.append(str(row["risk_category"]))
            synthetic_flags.add(str(row.get("is_synthetic", "true")).lower() == "true")
            sources.add(str(row.get("data_source", SYNTHETIC_DATA_SOURCE)))

    if not records:
        raise ValueError(f"Training dataset is empty: {csv_path}")

    X = features_to_matrix(records)
    y = np.array(targets, dtype=str)
    is_synthetic = any(synthetic_flags)
    data_source = ", ".join(sorted(sources))
    return X, y, is_synthetic, data_source


def _extract_aggregated_importances(pipeline: Pipeline) -> dict[str, float]:
    """Aggregate one-hot encoded importances back to logical feature names."""
    clf: RandomForestClassifier = pipeline.named_steps["classifier"]
    preprocessor: ColumnTransformer = pipeline.named_steps["preprocessor"]
    importances = clf.feature_importances_

    aggregated: dict[str, float] = {col: 0.0 for col in ALL_FEATURE_COLUMNS}
    num_count = len(NUMERIC_FEATURES)
    for idx, col in enumerate(NUMERIC_FEATURES):
        aggregated[col] = round(float(importances[idx]), 4)

    onehot: OneHotEncoder = preprocessor.named_transformers_["cat"].named_steps["onehot"]
    offset = num_count
    for col, categories in zip(CATEGORICAL_FEATURES, onehot.categories_):
        span = len(categories)
        aggregated[col] = round(float(np.sum(importances[offset : offset + span])), 4)
        offset += span

    return aggregated


def evaluate_pipeline(
    X: np.ndarray,
    y: np.ndarray,
    *,
    is_synthetic: bool,
    random_state: int = 42,
) -> dict[str, Any]:
    """Evaluate the RandomForest pipeline using stratified holdout and 5-fold CV."""
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, stratify=y, random_state=random_state
    )
    eval_pipe = build_risk_pipeline(random_state=random_state)
    eval_pipe.fit(X_train, y_train)

    y_pred = eval_pipe.predict(X_test)
    y_proba = eval_pipe.predict_proba(X_test)
    present_labels = [lbl for lbl in RISK_CATEGORIES if lbl in set(y_test)]

    try:
        roc_auc = round(
            float(
                roc_auc_score(
                    y_test,
                    y_proba,
                    labels=eval_pipe.classes_,
                    multi_class="ovr",
                    average="weighted",
                )
            ),
            4,
        )
    except ValueError:
        roc_auc = None

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=random_state)
    cv_scores = cross_val_score(
        build_risk_pipeline(random_state=random_state),
        X,
        y,
        cv=cv,
        scoring="f1_macro",
    )

    return {
        "evaluation_scope": (
            "SYNTHETIC_DEV_EVALUATION_ONLY" if is_synthetic else "HISTORICAL_DATASET_EVALUATION"
        ),
        "is_synthetic_dataset": is_synthetic,
        "test_samples": int(len(y_test)),
        "train_samples": int(len(y_train)),
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "precision_macro": round(
            float(precision_score(y_test, y_pred, average="macro", zero_division=0)), 4
        ),
        "recall_macro": round(
            float(recall_score(y_test, y_pred, average="macro", zero_division=0)), 4
        ),
        "f1_macro": round(
            float(f1_score(y_test, y_pred, average="macro", zero_division=0)), 4
        ),
        "f1_weighted": round(
            float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4
        ),
        "roc_auc_ovr_weighted": roc_auc,
        "cv_5fold_f1_macro_mean": round(float(np.mean(cv_scores)), 4),
        "cv_5fold_f1_macro_std": round(float(np.std(cv_scores)), 4),
        "labels": present_labels,
        "confusion_matrix": confusion_matrix(y_test, y_pred, labels=present_labels).tolist(),
        "classification_report": classification_report(
            y_test, y_pred, labels=present_labels, output_dict=True, zero_division=0
        ),
        "disclaimer": (
            "Synthetic dataset metrics measure internal model consistency on synthetic rules "
            "and MUST NOT be presented as real-world collision prediction accuracy."
            if is_synthetic
            else "Evaluated on historical dataset split; monitor drift on new field corridors."
        ),
    }


@dataclass(frozen=True)
class TrainedModelBundle:
    """In-memory trained model plus verified provenance and evaluation metadata."""

    pipeline: Pipeline
    model_version: str
    data_source: str
    is_synthetic_model: bool
    feature_importances: dict[str, float]
    evaluation_metrics: dict[str, Any]
    limitations: list[str]


def train_and_save_risk_model(
    dataset_path: Path,
    model_path: Path,
    metadata_path: Path,
    *,
    generate_if_missing: bool = True,
    random_state: int = 42,
) -> TrainedModelBundle:
    """Train the RandomForest risk pipeline, evaluate it, and save verified artifacts."""
    if not dataset_path.exists():
        if not generate_if_missing:
            raise FileNotFoundError(f"Risk dataset not found: {dataset_path}")
        write_synthetic_risk_dataset(dataset_path, n_samples=600, seed=random_state)

    X, y, is_synthetic, data_source = load_training_dataset(dataset_path)
    evaluation_metrics = evaluate_pipeline(X, y, is_synthetic=is_synthetic, random_state=random_state)

    final_pipeline = build_risk_pipeline(random_state=random_state)
    final_pipeline.fit(X, y)
    feature_importances = _extract_aggregated_importances(final_pipeline)

    model_version = MODEL_VERSION if is_synthetic else "rf_risk_v1.0_historical"
    limitations = list(BASE_PREDICTION_LIMITATIONS)
    if is_synthetic:
        limitations.append(
            f"Trained on {SYNTHETIC_DATASET_LABEL} ({data_source}); synthetic accuracy does not reflect real-world performance."
        )

    model_path.parent.mkdir(parents=True, exist_ok=True)
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(final_pipeline, model_path)
    artifact_sha256 = _compute_sha256(model_path)

    metadata = {
        "model_version": model_version,
        "estimator": "RandomForestClassifier",
        "model_selection_rationale": MODEL_SELECTION_RATIONALE,
        "data_source": data_source,
        "is_synthetic_model": is_synthetic,
        "feature_columns": ALL_FEATURE_COLUMNS,
        "feature_importances": feature_importances,
        "evaluation_metrics": evaluation_metrics,
        "limitations": limitations,
        "artifact_sha256": artifact_sha256,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return TrainedModelBundle(
        pipeline=final_pipeline,
        model_version=model_version,
        data_source=data_source,
        is_synthetic_model=is_synthetic,
        feature_importances=feature_importances,
        evaluation_metrics=evaluation_metrics,
        limitations=limitations,
    )


def load_verified_risk_model(
    model_path: Path,
    metadata_path: Path,
    *,
    allowed_dir: Path | None = None,
) -> TrainedModelBundle:
    """Safely verify integrity checksum and load the serialized Scikit-learn pipeline."""
    resolved_model = model_path.resolve()
    resolved_meta = metadata_path.resolve()

    if allowed_dir is not None:
        resolved_dir = allowed_dir.resolve()
        if resolved_dir not in resolved_model.parents or resolved_dir not in resolved_meta.parents:
            raise ValueError("Model artifact path must stay inside the configured artifacts directory.")

    if not resolved_model.exists() or not resolved_meta.exists():
        raise FileNotFoundError(
            f"Risk model artifacts not found at {resolved_model} / {resolved_meta}."
        )

    metadata = json.loads(resolved_meta.read_text(encoding="utf-8"))
    expected_sha256 = metadata.get("artifact_sha256")
    actual_sha256 = _compute_sha256(resolved_model)
    if not expected_sha256 or actual_sha256 != expected_sha256:
        raise RuntimeError(
            "Risk model artifact checksum verification failed; refusing to load untrusted or corrupted file."
        )

    loaded_obj = joblib.load(resolved_model)
    if not isinstance(loaded_obj, Pipeline) or not hasattr(loaded_obj, "predict_proba"):
        raise TypeError("Loaded artifact is not a valid Scikit-learn classification Pipeline.")

    return TrainedModelBundle(
        pipeline=loaded_obj,
        model_version=str(metadata["model_version"]),
        data_source=str(metadata["data_source"]),
        is_synthetic_model=bool(metadata.get("is_synthetic_model", True)),
        feature_importances=dict(metadata.get("feature_importances", {})),
        evaluation_metrics=dict(metadata.get("evaluation_metrics", {})),
        limitations=list(metadata.get("limitations", BASE_PREDICTION_LIMITATIONS)),
    )


@dataclass(frozen=True)
class RiskInferenceResult:
    """Result returned by RiskModelService.predict()."""

    risk_score: float
    risk_category: str
    risk_level_db: str
    class_probabilities: dict[str, float]
    contributing_factors: list[str]
    model_version: str
    data_source: str
    is_synthetic_model: bool
    prediction_limitations: list[str]
    missing_or_defaulted_inputs: list[str]


class RiskModelService:
    """Thread-safe lifecycle wrapper for loading and querying the risk estimation model."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bundle: TrainedModelBundle | None = None

    @property
    def is_loaded(self) -> bool:
        return self._bundle is not None

    def load_or_train(
        self,
        *,
        dataset_path: Path,
        model_path: Path,
        metadata_path: Path,
        allowed_dir: Path | None = None,
        auto_train: bool = True,
    ) -> TrainedModelBundle:
        """Load verified model artifacts, or train baseline synthetic model if missing."""
        with self._lock:
            if model_path.exists() and metadata_path.exists():
                self._bundle = load_verified_risk_model(
                    model_path, metadata_path, allowed_dir=allowed_dir
                )
            elif auto_train:
                self._bundle = train_and_save_risk_model(
                    dataset_path=dataset_path,
                    model_path=model_path,
                    metadata_path=metadata_path,
                    generate_if_missing=True,
                )
            else:
                raise FileNotFoundError(
                    "Risk model artifacts are missing and auto_train is disabled."
                )
            return self._bundle

    def predict(self, built: BuiltFeatures) -> RiskInferenceResult:
        """Estimate situational road-collision risk score, category, and contributing factors."""
        if self._bundle is None:
            raise RuntimeError("RiskModelService is not initialized. Load or train the model first.")

        X = features_to_matrix([built.features])
        probs = self._bundle.pipeline.predict_proba(X)[0]
        classes = [str(c) for c in self._bundle.pipeline.classes_]

        class_probabilities = {
            cls_name: round(float(prob), 4) for cls_name, prob in zip(classes, probs)
        }
        risk_score = round(
            float(
                np.clip(
                    sum(
                        prob * CATEGORY_SCORE_WEIGHTS.get(cls_name, 0.5)
                        for cls_name, prob in zip(classes, probs)
                    ),
                    0.0,
                    1.0,
                )
            ),
            4,
        )
        risk_category = _score_to_category(risk_score)
        contributing_factors = extract_contributing_factors(
            built, feature_importances=self._bundle.feature_importances
        )

        limitations = list(self._bundle.limitations)
        if built.missing_or_defaulted_inputs:
            limitations.append(
                f"Some contextual inputs were missing/defaulted: {', '.join(built.missing_or_defaulted_inputs)}."
            )

        return RiskInferenceResult(
            risk_score=risk_score,
            risk_category=risk_category,
            risk_level_db=risk_category.lower(),
            class_probabilities=class_probabilities,
            contributing_factors=contributing_factors,
            model_version=self._bundle.model_version,
            data_source=self._bundle.data_source,
            is_synthetic_model=self._bundle.is_synthetic_model,
            prediction_limitations=limitations,
            missing_or_defaulted_inputs=built.missing_or_defaulted_inputs,
        )


risk_model_service = RiskModelService()
