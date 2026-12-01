"""Module 1 verification tests: database schema, seeding, and baseline API endpoints."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, create_db_engine, get_db
from app.main import create_app
from app.models import Alert, Camera, Detection, RiskPrediction, RoadSegment
from app.seed import seed_sample_data


@pytest.fixture()
def test_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_wildlink.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )

    import app.models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seeded = seed_sample_data(db)
        assert seeded is True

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


def test_sqlite_tables_and_seeded_models(test_client: TestClient) -> None:
    """Ensure all 5 core tables exist and synthetic sample data is clearly labelled."""
    inspector = inspect(test_client.test_engine)  # type: ignore[attr-defined]
    table_names = set(inspector.get_table_names())
    assert {
        "road_segments",
        "cameras",
        "detections",
        "risk_predictions",
        "alerts",
    }.issubset(table_names)

    with test_client.session_factory() as db:  # type: ignore[attr-defined]
        assert db.query(RoadSegment).count() == 4
        assert db.query(Camera).count() == 5
        assert db.query(Detection).count() == 2
        assert db.query(RiskPrediction).count() == 1
        assert db.query(Alert).count() == 1
        assert db.query(Detection).filter(Detection.is_synthetic.is_(True)).count() == 2


def test_health_endpoint(test_client: TestClient) -> None:
    """GET /health returns status ok and confirms SQLite connectivity."""
    response = test_client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["app_name"] == "WILDLINK AI API"


def test_get_cameras(test_client: TestClient) -> None:
    """GET /api/v1/cameras returns seeded stations and supports filtering."""
    response = test_client.get("/api/v1/cameras")
    assert response.status_code == 200
    cameras = response.json()
    assert len(cameras) == 5
    assert all(cam["is_synthetic"] is True for cam in cameras)
    assert all(cam["capture_mode"] in {"image_upload", "manual_station"} for cam in cameras)

    filtered = test_client.get("/api/v1/cameras", params={"status": "maintenance"})
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["camera_code"] == "CAM-WL-05"


def test_get_road_segments(test_client: TestClient) -> None:
    """GET /api/v1/road-segments returns segments with parsed polyline geometry."""
    response = test_client.get("/api/v1/road-segments")
    assert response.status_code == 200
    segments = response.json()
    assert len(segments) == 4
    assert isinstance(segments[0]["geometry"], list)
    assert len(segments[0]["geometry"][0]) == 2
    assert all(seg["data_source"] == "synthetic_dev_seed" for seg in segments)

    filtered = test_client.get(
        "/api/v1/road-segments", params={"baseline_risk_level": "critical"}
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["code"] == "WL-SEG-02"
