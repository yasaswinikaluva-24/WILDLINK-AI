"""Tests for Global Wildlife Road-Safety Intelligence expansion (Modules 1-8 preserved)."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db, init_db
from app.main import create_app
from app.models.road_segment import RoadSegment
from app.seed import ensure_global_reference_data, seed_sample_data


def _build_global_test_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    init_db(engine)
    with TestingSession() as db:
        seed_sample_data(db)
        ensure_global_reference_data(db)

    app = create_app(enable_lifespan=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSession


def test_global_geography_hierarchy_boundaries_and_coverage():
    client, _ = _build_global_test_client()

    continents_resp = client.get("/api/v1/geography/continents")
    assert continents_resp.status_code == 200
    continents = continents_resp.json()
    cont_codes = {c["continent_code"] for c in continents}
    assert {"AF", "AS", "EU", "NA", "SA", "OC"}.issubset(cont_codes)
    asia = next(c for c in continents if c["continent_code"] == "AS")
    assert asia["road_segment_count"] == 4
    assert asia["countries_with_corridors"] == 1

    countries_resp = client.get("/api/v1/geography/countries?continent_code=EU")
    assert countries_resp.status_code == 200
    eu_countries = countries_resp.json()
    eu_iso3 = {c["iso_alpha3"] for c in eu_countries}
    # Natural Earth ISO_A3_EH preserves NOR and FRA cleanly
    assert {"DEU", "FRA", "NOR", "POL"}.issubset(eu_iso3)

    boundaries_resp = client.get("/api/v1/geography/boundaries?country_code=KEN")
    assert boundaries_resp.status_code == 200
    boundary_payload = boundaries_resp.json()
    assert boundary_payload["type"] == "FeatureCollection"
    assert boundary_payload["source_license"] == "Public Domain (Natural Earth)"
    assert boundary_payload["feature_count"] == 1
    ken_props = boundary_payload["features"][0]["properties"]
    assert ken_props["iso_alpha3"] == "KEN"
    assert ken_props["road_segment_count"] == 0
    assert ken_props["verified_incident_count"] == 0

    coverage_resp = client.get("/api/v1/geography/coverage")
    assert coverage_resp.status_code == 200
    cov = coverage_resp.json()
    assert cov["total_reference_countries"] >= 150
    assert cov["countries_with_corridors"] == 1
    assert cov["countries_with_real_verified_incidents"] == 0
    assert cov["countries_synthetic_only"] == 1
    assert cov["boundary_source_license"] == "Public Domain (Natural Earth)"


def test_global_incidents_flexible_admin_filtering_and_risk_analytics():
    client, TestingSession = _build_global_test_client()

    # Submit a real Kenyan sighting passing ISO alpha-2 ('KE') without requiring state/district
    ken_resp = client.post(
        "/api/v1/incidents",
        json={
            "species": "giraffe",
            "incident_at": "2026-11-28T20:15:00Z",
            "latitude": -1.3667,
            "longitude": 36.8333,
            "incident_type": "wildlife_sighting",
            "animal_count": 3,
            "country_code": "KE",
            "park_name": "Nairobi National Park",
            "reporter_name": "KWS Patrol",
            "reporter_role": "ranger",
            "description": "Giraffe herd crossing Mombasa Road perimeter.",
        },
    )
    assert ken_resp.status_code == 201
    ken_inc = ken_resp.json()["incident"]
    assert ken_inc["country_code"] == "KEN"
    assert ken_inc["continent_code"] == "AF"
    assert ken_inc["admin_region"] is None
    assert ken_inc["park_name"] == "Nairobi National Park"
    assert ken_inc["status"] == "submitted"

    # Verify it via review workflow
    rev_resp = client.post(
        f"/api/v1/incidents/{ken_inc['id']}/review",
        json={"status": "verified", "reviewed_by": "Regional Moderator"},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["incident"]["status"] == "verified"

    # Submit an unverified Australian kangaroo incident
    aus_resp = client.post(
        "/api/v1/incidents",
        json={
            "species": "kangaroo",
            "incident_at": "2026-11-29T06:10:00Z",
            "latitude": -35.2809,
            "longitude": 149.1300,
            "incident_type": "unverified_community_report",
            "animal_count": 2,
            "country_code": "AUS",
            "admin_region": "Australian Capital Territory",
        },
    )
    assert aus_resp.status_code == 201

    # Filter endpoints strictly by continent/country/bbox
    af_incidents = client.get("/api/v1/incidents?continent_code=AF").json()
    assert af_incidents["total"] == 1
    assert af_incidents["items"][0]["species"] == "giraffe"

    ind_segments = client.get("/api/v1/road-segments?country_code=IN").json()
    assert len(ind_segments) == 4
    empty_aus_segments = client.get("/api/v1/road-segments?country_code=AUS").json()
    assert empty_aus_segments == []

    # Analytics summary scoped to Africa returns only Kenyan verified sighting
    af_summary = client.get("/api/v1/analytics/summary?continent_code=AF").json()
    assert af_summary["total_incidents"] == 1
    assert af_summary["verified_real_incidents"] == 1
    assert af_summary["species_distribution"][0]["species"] == "giraffe"

    # Cascading filters reflect actual persisted country & park options
    filters_af = client.get("/api/v1/geography/filters?continent_code=AF&country_code=KEN").json()
    assert any(p["name"] == "Nairobi National Park" for p in filters_af["parks"])
    assert filters_af["corridors"] == []

    # Global risk scoring supports Australian kangaroo species weight honestly
    with TestingSession() as db:
        seg = db.scalar(select(RoadSegment).order_by(RoadSegment.id))
        assert seg is not None
        seg_id = seg.id

    risk_resp = client.post(
        "/api/v1/risk/predict",
        json={
            "road_segment_id": seg_id,
            "species": "kangaroo",
            "animal_count": 2,
            "weather_condition": "clear",
            "time_of_day": "dawn",
        },
    )
    assert risk_resp.status_code == 200
    assert risk_resp.json()["is_synthetic_model"] is True

    # Prevention filtering by country_code works cleanly
    client.post(f"/api/v1/prevention/analyze/{seg_id}")
    prev_ind = client.get("/api/v1/prevention/recommendations?country_code=IND").json()
    assert prev_ind["total"] >= 1
    assert prev_ind["items"][0]["country_code"] == "IND"
    prev_aus = client.get("/api/v1/prevention/recommendations?country_code=AUS").json()
    assert prev_aus["total"] == 0


def test_global_species_catalogue_and_lawful_data_importers():
    client, _ = _build_global_test_client()

    # Global species catalogue covers all 6 inhabited continents with honest COCO flags
    all_species = client.get("/api/v1/species").json()
    assert all_species["total"] >= 30
    by_code = {item["species_code"]: item for item in all_species["items"]}
    assert by_code["elephant"]["yolo_coco_supported"] is True
    assert by_code["giraffe"]["yolo_coco_supported"] is True
    assert by_code["kangaroo"]["yolo_coco_supported"] is False
    assert by_code["moose"]["yolo_coco_supported"] is False
    assert by_code["jaguar"]["yolo_coco_supported"] is False
    assert by_code["red_deer"]["yolo_coco_supported"] is False

    oc_species = client.get("/api/v1/species?continent_code=OC").json()
    assert any(item["species_code"] == "kangaroo" for item in oc_species["items"])

    # Registered lawful connectors & licenses exist
    sources = client.get("/api/v1/integrations/sources").json()
    keys = {s["source_key"]: s for s in sources}
    assert keys["natural_earth_admin0"]["connector_status"] == "active_bundled"
    assert "not_configured" in keys["osm_overpass_roads"]["connector_status"]

    sample_record = {
        "species": "moose",
        "incident_at": datetime(2026, 11, 20, 21, 0, tzinfo=timezone.utc).isoformat(),
        "latitude": 51.1784,
        "longitude": -115.5708,
        "incident_type": "confirmed_collision",
        "animal_count": 1,
        "country_code": "CAN",
        "admin_region": "Alberta",
        "park_name": "Banff National Park",
    }

    # Unconfirmed license is rejected on live import
    denied = client.post(
        "/api/v1/integrations/incidents/import",
        json={
            "source_key": "community_unverified_reports",
            "license_name": "CC-BY-4.0",
            "license_confirmed": False,
            "dry_run": False,
            "records": [sample_record],
        },
    )
    assert denied.status_code == 422

    # Dry-run succeeds without persisting
    dry = client.post(
        "/api/v1/integrations/incidents/import",
        json={
            "source_key": "community_unverified_reports",
            "license_name": "CC-BY-4.0",
            "license_confirmed": False,
            "dry_run": True,
            "records": [sample_record, {"species": "bad", "latitude": 999}],
        },
    )
    assert dry.status_code == 200
    assert dry.json()["records_imported"] == 1
    assert dry.json()["records_rejected"] == 1
    assert client.get("/api/v1/incidents?country_code=CAN").json()["total"] == 0

    # Community live import NEVER auto-verifies even if verify_as_official=True
    live_comm = client.post(
        "/api/v1/integrations/incidents/import",
        json={
            "source_key": "community_unverified_reports",
            "source_url": "https://example.org/community-banff",
            "license_name": "CC-BY-4.0",
            "license_confirmed": True,
            "dry_run": False,
            "verify_as_official": True,
            "imported_by": "Dataset Steward",
            "records": [sample_record],
        },
    )
    assert live_comm.status_code == 200
    assert live_comm.json()["records_imported"] == 1
    can_inc = client.get("/api/v1/incidents?country_code=CAN").json()["items"][0]
    assert can_inc["status"] == "submitted"
    assert can_inc["provenance_url"] == "https://example.org/community-banff"
    assert can_inc["data_license"] == "CC-BY-4.0"
