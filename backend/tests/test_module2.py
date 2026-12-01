"""Module 2 verification tests: feature engineering, RandomForest training/loading, and risk API."""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.ai.feature_builder import (
    ALL_FEATURE_COLUMNS,
    build_feature_record,
    extract_contributing_factors,
    haversine_km,
)
from app.ai.risk_model import (
    RiskModelService,
    load_verified_risk_model,
    train_and_save_risk_model,
)
from app.ai.synthetic_data import write_synthetic_risk_dataset
from app.database import Base, create_db_engine, get_db
from app.main import create_app
from app.models import RiskPrediction
from app.seed import seed_sample_data


def test_feature_builder_complete_and_missing_inputs() -> None:
    """Feature builder computes geometry, handles missing context, and flags defaults."""
    segment = {
        "start_lat": 11.5842,
        "start_lng": 76.5418,
        "end_lat": 11.6015,
        "end_lng": 76.5634,
        "speed_limit_kmh": 50,
        "habitat_type": "tropical_dry_deciduous",
        "baseline_risk_level": "high",
        "historical_incident_count": 14,
    }
    assert haversine_km(11.5842, 76.5418, 11.6015, 76.5634) > 2.0

    built_full = build_feature_record(
        segment,
        recent_detection_count=2,
        weather_condition="fog",
        time_of_day="dusk",
        visibility_meters=70,
        traffic_volume_level="high",
        species="elephant",
        animal_count=3,
        observed_at=datetime(2026, 11, 28, 18, 30, tzinfo=timezone.utc),
    )
    assert set(built_full.features.keys()) == set(ALL_FEATURE_COLUMNS)
    assert built_full.features["species_hazard_weight"] == 0.95
    assert built_full.features["is_low_light"] == 1
    assert built_full.missing_or_defaulted_inputs == []

    factors = extract_contributing_factors(built_full)
    assert any("elephant" in factor for factor in factors)
    assert any("visibility" in factor for factor in factors)

    built_sparse = build_feature_record(segment)
    assert len(built_sparse.missing_or_defaulted_inputs) >= 4
    assert built_sparse.features["species_group"] == "none_reported"
    assert built_sparse.features["animal_count"] == 0


def test_training_evaluation_and_safe_checksum_loading(tmp_path: Path) -> None:
    """Model trains on clearly labelled synthetic data, evaluates, and verifies SHA-256 on load."""
    dataset_path = tmp_path / "synthetic_risk.csv"
    model_path = tmp_path / "artifacts" / "risk_model.joblib"
    meta_path = tmp_path / "artifacts" / "risk_model_metadata.json"

    write_synthetic_risk_dataset(dataset_path, n_samples=240, seed=42)
    bundle = train_and_save_risk_model(
        dataset_path=dataset_path,
        model_path=model_path,
        metadata_path=meta_path,
        generate_if_missing=False,
    )

    assert bundle.is_synthetic_model is True
    assert bundle.evaluation_metrics["evaluation_scope"] == "SYNTHETIC_DEV_EVALUATION_ONLY"
    assert 0.0 <= bundle.evaluation_metrics["accuracy"] <= 1.0
    assert 0.0 <= bundle.evaluation_metrics["f1_macro"] <= 1.0
    assert model_path.exists()
    assert meta_path.exists()

    loaded = load_verified_risk_model(
        model_path, meta_path, allowed_dir=tmp_path / "artifacts"
    )
    assert loaded.model_version == bundle.model_version

    # Tampered metadata/artifact checksum must be rejected
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["artifact_sha256"] = "0" * 64
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(RuntimeError, match="checksum verification failed"):
        load_verified_risk_model(model_path, meta_path, allowed_dir=tmp_path / "artifacts")


def test_risk_model_service_inference(tmp_path: Path) -> None:
    """Inference produces bounded risk_score, valid category, and higher risk for severe scenarios."""
    service = RiskModelService()
    service.load_or_train(
        dataset_path=tmp_path / "synthetic_risk.csv",
        model_path=tmp_path / "artifacts" / "risk_model.joblib",
        metadata_path=tmp_path / "artifacts" / "risk_model_metadata.json",
        allowed_dir=tmp_path / "artifacts",
        auto_train=True,
    )

    low_segment = {
        "start_lat": 11.55,
        "start_lng": 76.67,
        "end_lat": 11.56,
        "end_lng": 76.69,
        "speed_limit_kmh": 40,
        "habitat_type": "scrub_savanna",
        "baseline_risk_level": "low",
        "historical_incident_count": 1,
    }
    high_segment = {
        "start_lat": 11.66,
        "start_lng": 76.62,
        "end_lat": 11.68,
        "end_lng": 76.65,
        "speed_limit_kmh": 80,
        "habitat_type": "dense_woodland",
        "baseline_risk_level": "critical",
        "historical_incident_count": 24,
    }

    low_res = service.predict(
        build_feature_record(
            low_segment,
            weather_condition="clear",
            time_of_day="day",
            visibility_meters=800,
            traffic_volume_level="low",
            species="none_reported",
            animal_count=0,
        )
    )
    high_res = service.predict(
        build_feature_record(
            high_segment,
            recent_detection_count=3,
            weather_condition="fog",
            time_of_day="night",
            visibility_meters=45,
            traffic_volume_level="high",
            species="elephant",
            animal_count=4,
        )
    )

    assert 0.0 <= low_res.risk_score <= 1.0
    assert 0.0 <= high_res.risk_score <= 1.0
    assert high_res.risk_score > low_res.risk_score
    assert low_res.risk_category in {"Low", "Moderate", "High", "Critical"}
    assert high_res.risk_category in {"High", "Critical"}
    assert high_res.is_synthetic_model is True


@pytest.fixture()
def risk_api_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Isolated TestClient wired to temp SQLite DB and temp trained risk model."""
    db_file = tmp_path / "test_risk.db"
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


def test_post_risk_predict_persists_and_returns_metadata(risk_api_client: TestClient) -> None:
    """POST /api/v1/risk/predict stores prediction in SQLite and returns full metadata."""
    resp = risk_api_client.post(
        "/api/v1/risk/predict",
        json={
            "road_segment_id": 1,
            "weather_condition": "fog",
            "time_of_day": "dusk",
            "visibility_meters": 65,
            "traffic_volume_level": "high",
            "species": "elephant",
            "animal_count": 2,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["road_segment_id"] == 1
    assert data["prediction_id"] is not None
    assert 0.0 <= data["risk_score"] <= 1.0
    assert data["risk_category"] in {"Low", "Moderate", "High", "Critical"}
    assert len(data["contributing_factors"]) >= 1
    assert data["model_version"].startswith("rf_risk_")
    assert data["is_synthetic_model"] is True
    assert len(data["prediction_limitations"]) >= 1
    assert data["missing_or_defaulted_inputs"] == []

    with risk_api_client.session_factory() as db:  # type: ignore[attr-defined]
        stored = db.get(RiskPrediction, data["prediction_id"])
        assert stored is not None
        assert stored.road_segment_id == 1
        assert stored.risk_score == pytest.approx(data["risk_score"], rel=1e-4)


def test_post_risk_predict_handles_missing_and_invalid_inputs(risk_api_client: TestClient) -> None:
    """Gracefully handles missing contextual fields and rejects nonexistent IDs or bad payloads."""
    sparse_resp = risk_api_client.post(
        "/api/v1/risk/predict",
        json={"road_segment_id": 4},
    )
    assert sparse_resp.status_code == 200
    sparse_data = sparse_resp.json()
    assert len(sparse_data["missing_or_defaulted_inputs"]) >= 4

    missing_seg = risk_api_client.post(
        "/api/v1/risk/predict",
        json={"road_segment_id": 9999},
    )
    assert missing_seg.status_code == 404

    mismatch_det = risk_api_client.post(
        "/api/v1/risk/predict",
        json={"road_segment_id": 4, "detection_id": 1},
    )
    assert mismatch_det.status_code == 422

    bad_visibility = risk_api_client.post(
        "/api/v1/risk/predict",
        json={"road_segment_id": 1, "visibility_meters": -10},
    )
    assert bad_visibility.status_code == 422


def test_get_risk_road_segments(risk_api_client: TestClient) -> None:
    """GET /api/v1/risk/road-segments returns all corridors with latest or live risk scores."""
    resp = risk_api_client.get("/api/v1/risk/road-segments")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 4
    sources = {item["prediction_source"] for item in items}
    assert "stored_prediction" in sources
    assert "on_demand_baseline_inference" in sources
    for item in items:
        assert item["risk_category"] in {"Low", "Moderate", "High", "Critical"}
        assert isinstance(item["geometry"], list)
        assert len(item["prediction_limitations"]) >= 1

    refreshed = risk_api_client.get("/api/v1/risk/road-segments", params={"refresh": "true"})
    assert refreshed.status_code == 200
    assert all(
        item["prediction_source"] == "on_demand_baseline_inference"
        for item in refreshed.json()
    )
