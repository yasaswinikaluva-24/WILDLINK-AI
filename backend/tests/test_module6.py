"""Module 6 verification tests: rule-based prevention engine, duplicate prevention, status & APIs."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, create_db_engine, get_db
from app.main import create_app
from app.models import PreventionRecommendation
from app.seed import seed_sample_data


@pytest.fixture()
def prevention_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Isolated TestClient backed by temp SQLite DB and Module 2 risk model."""
    db_file = tmp_path / "test_module6.db"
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
        client.test_engine = test_engine  # type: ignore[attr-defined]
        client.session_factory = TestingSessionLocal  # type: ignore[attr-defined]
        yield client

    test_engine.dispose()


def test_prevention_table_indexes_and_insufficient_evidence(
    prevention_client: TestClient,
) -> None:
    """Verifies DB indexes and low-confidence advisory when segment evidence is insufficient."""
    inspector = inspect(prevention_client.test_engine)  # type: ignore[attr-defined]
    index_names = {idx["name"] for idx in inspector.get_indexes("prevention_recommendations")}
    assert "ix_prevention_segment_intervention" in index_names
    assert "ix_prevention_status_priority" in index_names

    # Segment 4 (WL-SEG-04) has low baseline, 2 historical count, 0 incidents/detections/risk
    resp = prevention_client.post("/api/v1/prevention/analyze/4")
    assert resp.status_code == 200
    body = resp.json()
    assert body["evidence_summary"]["evidence_tier"] == "insufficient_evidence"
    assert body["created_count"] == 1
    assert len(body["recommendations"]) == 1
    rec = body["recommendations"][0]
    assert rec["intervention_code"] == "insufficient_evidence_advisory"
    assert rec["priority"] == "Low"
    assert rec["requires_human_review"] is True
    assert rec["status"] == "proposed"

    missing = prevention_client.post("/api/v1/prevention/analyze/9999")
    assert missing.status_code == 404


def test_synthetic_only_and_unverified_reports_respect_guardrails(
    prevention_client: TestClient,
) -> None:
    """Synthetic-only and unverified reports cap priority and avoid major infrastructure claims."""
    # Segment 2 has seeded synthetic prediction (0.87) & synthetic detection only
    syn_resp = prevention_client.post("/api/v1/prevention/analyze/2")
    assert syn_resp.status_code == 200
    syn_data = syn_resp.json()
    assert syn_data["evidence_summary"]["evidence_tier"] == "synthetic_or_model_only"
    codes = {r["intervention_code"] for r in syn_data["recommendations"]}
    assert "wildlife_crossing_feasibility" not in codes
    assert "fencing_feasibility_assessment" not in codes
    assert all(r["is_synthetic_basis"] is True for r in syn_data["recommendations"])
    assert all(r["priority"] in {"Low", "Moderate"} for r in syn_data["recommendations"])

    # Segment 3 has 0 synthetic risk prediction; submit an unverified community report on segment 3
    now_iso = datetime.now(timezone.utc).isoformat()
    created_inc = prevention_client.post(
        "/api/v1/incidents",
        json={
            "species": "wild_boar",
            "incident_at": now_iso,
            "latitude": 11.7034,
            "longitude": 76.2685,
            "road_segment_id": 3,
            "incident_type": "unverified_community_report",
            "animal_count": 2,
            "reporter_role": "community",
        },
    )
    assert created_inc.status_code == 201

    unver_resp = prevention_client.post("/api/v1/prevention/analyze/3")
    assert unver_resp.status_code == 200
    unver_data = unver_resp.json()
    assert unver_data["evidence_summary"]["evidence_tier"] == "unverified_reports_only"
    assert all(r["priority"] in {"Low", "Moderate"} for r in unver_data["recommendations"])
    assert "wildlife_crossing_feasibility" not in {
        r["intervention_code"] for r in unver_data["recommendations"]
    }


def test_verified_collisions_duplicate_prevention_and_status_workflow(
    prevention_client: TestClient,
) -> None:
    """Verified real collisions produce High/Critical assessments, deduplicate on rerun, and update status."""
    t0 = datetime(2026, 11, 27, 19, 30, tzinfo=timezone.utc)

    for idx, species in enumerate(["elephant", "spotted_deer"]):
        inc_resp = prevention_client.post(
            "/api/v1/incidents",
            json={
                "species": species,
                "incident_at": (t0 + timedelta(days=idx)).isoformat(),
                "latitude": 11.5901 + idx * 0.004,
                "longitude": 76.5492 + idx * 0.004,
                "road_segment_id": 1,
                "incident_type": "confirmed_collision",
                "animal_count": 1,
                "reporter_role": "ranger",
            },
        )
        assert inc_resp.status_code == 201
        inc_id = inc_resp.json()["incident"]["id"]
        rev_resp = prevention_client.post(
            f"/api/v1/incidents/{inc_id}/review",
            json={"status": "verified", "reviewed_by": "Field Lead"},
        )
        assert rev_resp.status_code == 200

    first_run = prevention_client.post("/api/v1/prevention/analyze/1")
    assert first_run.status_code == 200
    first_body = first_run.json()
    assert first_body["evidence_summary"]["evidence_tier"] == "mixed_verified_and_model"
    assert first_body["evidence_summary"]["verified_real_collisions"] == 2
    assert first_body["created_count"] >= 4
    codes = {r["intervention_code"] for r in first_body["recommendations"]}
    assert "wildlife_crossing_feasibility" in codes
    assert "fencing_feasibility_assessment" in codes
    assert "speed_management_assessment" in codes
    assert any(r["priority"] in {"High", "Critical"} for r in first_body["recommendations"])
    assert all(r["is_synthetic_basis"] is False for r in first_body["recommendations"])

    # Dismiss one recommendation, then rerun analysis -> updates existing, skips dismissed, 0 duplicates
    target_rec = first_body["recommendations"][0]
    dismissed = prevention_client.patch(
        f"/api/v1/prevention/recommendations/{target_rec['id']}/status",
        json={
            "status": "dismissed",
            "reviewed_by": "Transport Engineer",
            "review_notes": "Not feasible at this curve.",
        },
    )
    assert dismissed.status_code == 200
    assert dismissed.json()["status"] == "dismissed"

    second_run = prevention_client.post("/api/v1/prevention/analyze/1")
    assert second_run.status_code == 200
    second_body = second_run.json()
    assert second_body["created_count"] == 0
    assert second_body["skipped_dismissed_count"] == 1
    assert second_body["updated_count"] == len(first_body["recommendations"]) - 1

    with prevention_client.session_factory() as db:  # type: ignore[attr-defined]
        db_count = (
            db.query(PreventionRecommendation)
            .filter(PreventionRecommendation.road_segment_id == 1)
            .count()
        )
        assert db_count == len(first_body["recommendations"])

    # Approve another recommendation -> invalid transition check + valid transition
    other_rec = first_body["recommendations"][1]
    bad_transition = prevention_client.patch(
        f"/api/v1/prevention/recommendations/{other_rec['id']}/status",
        json={"status": "implemented", "reviewed_by": "Admin"},
    )
    assert bad_transition.status_code == 422

    approved = prevention_client.patch(
        f"/api/v1/prevention/recommendations/{other_rec['id']}/status",
        json={"status": "approved", "reviewed_by": "Conservation Officer"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    # Detail, list filters, and summary endpoints
    detail = prevention_client.get(
        f"/api/v1/prevention/recommendations/{other_rec['id']}"
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == other_rec["id"]

    filtered = prevention_client.get(
        "/api/v1/prevention/recommendations",
        params={"road_segment_id": 1, "status": "approved"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1

    summary = prevention_client.get("/api/v1/prevention/summary")
    assert summary.status_code == 200
    s_data = summary.json()
    assert s_data["total_recommendations"] == len(first_body["recommendations"])
    assert s_data["verified_evidence_backed_count"] == len(first_body["recommendations"])
    assert s_data["status_breakdown"]["approved"] == 1
    assert s_data["status_breakdown"]["dismissed"] == 1
