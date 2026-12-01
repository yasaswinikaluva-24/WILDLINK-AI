"""Module 4 verification tests: incident management, duplicate flagging, review, and geospatial analytics."""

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
from app.models import RoadSegment, WildlifeIncident
from app.seed import seed_sample_data


@pytest.fixture()
def incident_api_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Isolated TestClient backed by temp SQLite DB and Module 2 risk model."""
    db_file = tmp_path / "test_module4.db"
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


def test_incident_table_indexes_and_validation(incident_api_client: TestClient) -> None:
    """Verifies wildlife_incidents indexes exist and invalid inputs are rejected."""
    inspector = inspect(incident_api_client.test_engine)  # type: ignore[attr-defined]
    index_names = {idx["name"] for idx in inspector.get_indexes("wildlife_incidents")}
    assert "ix_wildlife_incidents_lat_lng" in index_names
    assert "ix_wildlife_incidents_status_incident_at" in index_names

    now_iso = datetime.now(timezone.utc).isoformat()
    bad_coords = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "elephant",
            "incident_at": now_iso,
            "latitude": 120.0,
            "longitude": 76.5,
            "incident_type": "wildlife_sighting",
        },
    )
    assert bad_coords.status_code == 422

    future_dt = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    bad_date = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "elephant",
            "incident_at": future_dt,
            "latitude": 11.59,
            "longitude": 76.55,
            "incident_type": "wildlife_sighting",
        },
    )
    assert bad_date.status_code == 422

    missing_seg = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "elephant",
            "incident_at": now_iso,
            "latitude": 11.59,
            "longitude": 76.55,
            "road_segment_id": 9999,
            "incident_type": "wildlife_sighting",
        },
    )
    assert missing_seg.status_code == 404


def test_submit_community_report_and_duplicate_flagging(
    incident_api_client: TestClient,
) -> None:
    """Community reports always start as 'submitted' and nearby duplicates are flagged, never deleted."""
    base_time = datetime(2026, 11, 25, 18, 30, tzinfo=timezone.utc)

    first = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "Asian Elephant",
            "incident_at": base_time.isoformat(),
            "latitude": 11.5901,
            "longitude": 76.5492,
            "road_segment_id": 1,
            "incident_type": "unverified_community_report",
            "animal_count": 2,
            "description": "Elephants spotted near highway shoulder.",
            "evidence_references": ["photo_001.jpg"],
            "reporter_name": "Local Driver",
            "reporter_role": "community",
        },
    )
    assert first.status_code == 201
    first_data = first.json()
    assert first_data["incident"]["status"] == "submitted"
    assert first_data["incident"]["species"] == "asian_elephant"
    assert first_data["incident"]["is_flagged_duplicate"] is False
    assert first_data["duplicate_warning"] is None

    # Second report 120m away and 30 minutes later -> flagged as possible duplicate
    dup = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "asian_elephant",
            "incident_at": (base_time + timedelta(minutes=30)).isoformat(),
            "latitude": 11.5910,
            "longitude": 76.5495,
            "road_segment_id": 1,
            "incident_type": "wildlife_sighting",
            "animal_count": 2,
            "reporter_role": "community",
        },
    )
    assert dup.status_code == 201
    dup_data = dup.json()
    assert dup_data["incident"]["status"] == "submitted"
    assert dup_data["incident"]["is_flagged_duplicate"] is True
    assert dup_data["incident"]["possible_duplicate_of_id"] == first_data["incident"]["id"]
    assert dup_data["duplicate_warning"] is not None

    # Both reports are preserved in SQLite (never auto-deleted)
    listing = incident_api_client.get("/api/v1/incidents", params={"flagged_duplicate": "true"})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    all_listing = incident_api_client.get("/api/v1/incidents")
    assert all_listing.json()["total"] == 2


def test_incident_review_workflow_and_risk_integration(
    incident_api_client: TestClient,
) -> None:
    """Only verified incidents with segment context update Module 2 risk and segment counts."""
    t0 = datetime(2026, 11, 26, 19, 15, tzinfo=timezone.utc)

    # 1. Create a collision report and verify status transitions + idempotent history count
    created = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "spotted_deer",
            "incident_at": t0.isoformat(),
            "latitude": 11.5958,
            "longitude": 76.5561,
            "road_segment_id": 1,
            "incident_type": "confirmed_collision",
            "animal_count": 1,
            "reporter_name": "Ranger Unit A",
            "reporter_role": "ranger",
        },
    ).json()["incident"]

    with incident_api_client.session_factory() as db:  # type: ignore[attr-defined]
        seg_before = db.get(RoadSegment, 1)
        assert seg_before is not None
        initial_hist = seg_before.historical_incident_count

    # Move to under_review -> no risk update yet
    under_rev = incident_api_client.post(
        f"/api/v1/incidents/{created['id']}/review",
        json={
            "status": "under_review",
            "reviewed_by": "Field Supervisor",
            "review_notes": "Checking ranger log.",
        },
    )
    assert under_rev.status_code == 200
    assert under_rev.json()["risk_update"] is None

    # Verify -> increments historical_incident_count once and persists Module 2 RiskPrediction
    verified = incident_api_client.post(
        f"/api/v1/incidents/{created['id']}/review",
        json={
            "status": "verified",
            "reviewed_by": "Field Supervisor",
            "review_notes": "Confirmed via field inspection.",
        },
    )
    assert verified.status_code == 200
    ver_body = verified.json()
    assert ver_body["incident"]["status"] == "verified"
    assert ver_body["incident"]["counted_in_history"] is True
    assert ver_body["risk_update"] is not None
    assert ver_body["risk_update"]["prediction_id"] is not None

    with incident_api_client.session_factory() as db:  # type: ignore[attr-defined]
        seg_after = db.get(RoadSegment, 1)
        assert seg_after is not None
        assert seg_after.historical_incident_count == initial_hist + 1

    # Re-reviewing as verified must NOT double-count historical_incident_count
    re_verified = incident_api_client.post(
        f"/api/v1/incidents/{created['id']}/review",
        json={"status": "verified", "reviewed_by": "Auditor"},
    )
    assert re_verified.status_code == 200
    with incident_api_client.session_factory() as db:  # type: ignore[attr-defined]
        assert db.get(RoadSegment, 1).historical_incident_count == initial_hist + 1

    # 2. Rejected incident cannot transition directly to verified
    rejected_inc = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "unknown",
            "incident_at": (t0 + timedelta(hours=3)).isoformat(),
            "latitude": 11.7034,
            "longitude": 76.2685,
            "incident_type": "unverified_community_report",
            "reporter_role": "community",
        },
    ).json()["incident"]
    rej = incident_api_client.post(
        f"/api/v1/incidents/{rejected_inc['id']}/review",
        json={"status": "rejected", "reviewed_by": "Mod1"},
    )
    assert rej.status_code == 200
    assert rej.json()["risk_update"] is None

    bad_reverify = incident_api_client.post(
        f"/api/v1/incidents/{rejected_inc['id']}/review",
        json={"status": "verified", "reviewed_by": "Mod1"},
    )
    assert bad_reverify.status_code == 422


def test_edit_incident_and_geospatial_analytics(
    incident_api_client: TestClient,
) -> None:
    """Tests PATCH editing, hotspot clustering, trends, and unverified exclusion defaults."""
    t1 = datetime(2026, 11, 20, 6, 30, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 21, 18, 45, tzinfo=timezone.utc)

    # Create 2 verified incidents near Bandipur KM 4-8 (segment 2) and 1 unverified community report
    inc1 = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "elephant",
            "incident_at": t1.isoformat(),
            "latitude": 11.6682,
            "longitude": 76.6330,
            "road_segment_id": 2,
            "incident_type": "wildlife_sighting",
            "animal_count": 3,
            "reporter_role": "ranger",
        },
    ).json()["incident"]
    inc2 = incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "sambar",
            "incident_at": t2.isoformat(),
            "latitude": 11.6695,
            "longitude": 76.6340,
            "road_segment_id": 2,
            "incident_type": "confirmed_collision",
            "animal_count": 1,
            "reporter_role": "ranger",
        },
    ).json()["incident"]
    # Unverified community report elsewhere (should stay excluded from default hotspots)
    incident_api_client.post(
        "/api/v1/incidents",
        json={
            "species": "peacock",
            "incident_at": t2.isoformat(),
            "latitude": 11.5576,
            "longitude": 76.6868,
            "road_segment_id": 4,
            "incident_type": "unverified_community_report",
            "reporter_role": "community",
        },
    )

    # Edit inc1 animal_count before verifying
    patched = incident_api_client.patch(
        f"/api/v1/incidents/{inc1['id']}",
        json={"animal_count": 4, "description": "Updated herd count."},
    )
    assert patched.status_code == 200
    assert patched.json()["animal_count"] == 4

    # Verify inc1 and inc2
    incident_api_client.post(
        f"/api/v1/incidents/{inc1['id']}/review",
        json={"status": "verified", "reviewed_by": "RangerLead"},
    )
    incident_api_client.post(
        f"/api/v1/incidents/{inc2['id']}/review",
        json={"status": "verified", "reviewed_by": "RangerLead"},
    )

    # Default hotspots -> verified only (1 cluster around Bandipur segment 2 with 2 incidents)
    hotspots = incident_api_client.get("/api/v1/analytics/hotspots")
    assert hotspots.status_code == 200
    h_data = hotspots.json()
    assert h_data["include_unverified"] is False
    assert len(h_data["hotspots"]) == 1
    assert h_data["hotspots"][0]["incident_count"] == 2
    assert h_data["hotspots"][0]["verified_count"] == 2
    assert h_data["hotspots"][0]["confirmed_collision_count"] == 1
    assert h_data["hotspots"][0]["nearest_road_segment_code"] == "WL-SEG-02"
    assert any("do NOT prove" in lim for lim in h_data["limitations"])

    # Including unverified -> includes the Sigur community report as a 2nd cluster
    hotspots_all = incident_api_client.get(
        "/api/v1/analytics/hotspots", params={"include_unverified": "true"}
    )
    assert hotspots_all.status_code == 200
    assert len(hotspots_all.json()["hotspots"]) == 2

    # Trends & summary
    trends = incident_api_client.get("/api/v1/analytics/trends", params={"granularity": "day"})
    assert trends.status_code == 200
    t_data = trends.json()
    assert len(t_data["trends"]) == 2
    assert t_data["time_of_day_distribution"]["dawn"] == 1
    assert t_data["time_of_day_distribution"]["dusk"] == 1
    assert {s["species"] for s in t_data["species_distribution"]} == {"elephant", "sambar"}

    summary = incident_api_client.get("/api/v1/analytics/summary")
    assert summary.status_code == 200
    s_data = summary.json()
    assert s_data["total_incidents"] == 3
    assert s_data["status_breakdown"]["verified"] == 2
    assert s_data["status_breakdown"]["submitted"] == 1
    assert len(s_data["road_segment_counts"]) == 4
