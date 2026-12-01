"""Global geographic hierarchy, Natural Earth boundary GeoJSON service, and cascading filters."""

from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.detection import Detection
from app.models.geography import GeographicRegion
from app.models.incident import WildlifeIncident
from app.models.road_segment import RoadSegment
from app.services.species_catalogue import GLOBAL_SPECIES_CATALOGUE

BOUNDARY_SOURCE_NAME = "Natural Earth 1:110m Admin 0 Countries"
BOUNDARY_SOURCE_URL = (
    "https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_admin_0_countries.geojson"
)
BOUNDARY_SOURCE_LICENSE = "Public Domain (Natural Earth)"
BOUNDARY_LIMITATIONS: list[str] = [
    "Country boundaries use Natural Earth 1:110m Admin 0 generalized geometry (Public Domain) for global overview only, not legal or cadastral precision.",
    "Only regions with persisted road corridors, detections, or reported incidents contain operational wildlife telemetry; absence of markers in other countries reflects zero ingested data, not zero collisions.",
]

CONTINENT_METADATA: dict[str, tuple[str, float, float]] = {
    "AF": ("Africa", 1.5, 20.0),
    "AS": ("Asia", 34.0, 95.0),
    "EU": ("Europe", 52.0, 15.0),
    "NA": ("North America", 44.0, -100.0),
    "SA": ("South America", -15.0, -60.0),
    "OC": ("Australia & Oceania", -24.0, 134.0),
    "AN": ("Antarctica", -78.0, 0.0),
}

NATURAL_EARTH_CONTINENT_MAP: dict[str, str] = {
    "Africa": "AF",
    "Asia": "AS",
    "Europe": "EU",
    "North America": "NA",
    "South America": "SA",
    "Oceania": "OC",
    "Antarctica": "AN",
    "Seven seas (open ocean)": "AF",
}


def _extract_coords_recursive(coords: Any, collector: list[tuple[float, float]]) -> None:
    if not isinstance(coords, list) or not coords:
        return
    if isinstance(coords[0], (int, float)) and len(coords) >= 2:
        collector.append((float(coords[0]), float(coords[1])))
        return
    for item in coords:
        _extract_coords_recursive(item, collector)


def _compute_geometry_bbox_and_center(
    geometry: dict[str, Any] | None,
) -> tuple[list[float] | None, float | None, float | None]:
    if not geometry:
        return None, None, None
    points: list[tuple[float, float]] = []
    _extract_coords_recursive(geometry.get("coordinates"), points)
    if not points:
        return None, None, None
    lngs = [p[0] for p in points]
    lats = [p[1] for p in points]
    min_lng, max_lng = round(min(lngs), 4), round(max(lngs), 4)
    min_lat, max_lat = round(min(lats), 4), round(max(lats), 4)
    center_lat = round((min_lat + max_lat) / 2.0, 4)
    center_lng = round((min_lng + max_lng) / 2.0, 4)
    return [min_lng, min_lat, max_lng, max_lat], center_lat, center_lng


def _clean_iso(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip().upper()
    if val in {"-99", "-1", ""}:
        return None
    return val


@lru_cache(maxsize=2)
def load_natural_earth_countries(path_str: str | None = None) -> list[dict[str, Any]]:
    """Load and parse Natural Earth 1:110m Admin 0 country features cleanly."""
    target_path = Path(path_str) if path_str else settings.natural_earth_countries_path
    if not target_path.exists():
        return []

    with target_path.open("r", encoding="utf-8") as handle:
        raw_geojson = json.load(handle)

    parsed: list[dict[str, Any]] = []
    seen_iso3: set[str] = set()
    for feat in raw_geojson.get("features", []):
        props = feat.get("properties") or {}
        iso3 = _clean_iso(props.get("ISO_A3_EH")) or _clean_iso(props.get("ISO_A3"))
        iso2 = _clean_iso(props.get("ISO_A2_EH")) or _clean_iso(props.get("ISO_A2"))
        name = (props.get("NAME_LONG") or props.get("NAME") or props.get("ADMIN") or "").strip()
        ne_continent = (props.get("CONTINENT") or "").strip()
        continent_code = NATURAL_EARTH_CONTINENT_MAP.get(ne_continent)
        if not iso3 or not name or not continent_code or iso3 in seen_iso3:
            continue
        seen_iso3.add(iso3)
        bbox, center_lat, center_lng = _compute_geometry_bbox_and_center(feat.get("geometry"))
        parsed.append(
            {
                "iso_alpha3": iso3,
                "iso_alpha2": iso2,
                "name": name,
                "continent_code": continent_code,
                "continent_name": CONTINENT_METADATA[continent_code][0],
                "subregion": props.get("SUBREGION") or None,
                "bbox": bbox,
                "center_lat": center_lat,
                "center_lng": center_lng,
                "geometry": feat.get("geometry"),
            }
        )
    parsed.sort(key=lambda item: item["name"])
    return parsed


def resolve_country_filter(country_code: str | None) -> str | None:
    """Resolve ISO alpha-2 or alpha-3 input to canonical uppercase ISO alpha-3."""
    if not country_code or not country_code.strip():
        return None
    needle = country_code.strip().upper()
    countries = load_natural_earth_countries()
    for entry in countries:
        if needle in {entry["iso_alpha3"], entry["iso_alpha2"]}:
            return entry["iso_alpha3"]
    return needle


def resolve_continent_for_country(country_code: str | None) -> str | None:
    """Return continent code for an ISO country code if known in Natural Earth reference."""
    norm = resolve_country_filter(country_code)
    if not norm:
        return None
    for entry in load_natural_earth_countries():
        if entry["iso_alpha3"] == norm:
            return entry["continent_code"]
    return None


def ensure_global_reference_geography(db: Session) -> None:
    """Idempotently populate World -> Continents -> Natural Earth Countries and attach seeded sample corridor geography."""
    existing_by_code: dict[str, GeographicRegion] = {
        row.code: row for row in db.scalars(select(GeographicRegion)).all()
    }

    world = existing_by_code.get("WORLD")
    if world is None:
        world = GeographicRegion(
            level="world",
            code="WORLD",
            name="Global / World",
            center_lat=15.0,
            center_lng=10.0,
            bbox_json=json.dumps([-180.0, -90.0, 180.0, 90.0]),
            source_name="WILDLINK Global Reference",
            source_license="Public Domain",
            is_synthetic=False,
        )
        db.add(world)
        db.flush()
        existing_by_code["WORLD"] = world

    for cont_code, (cont_name, c_lat, c_lng) in CONTINENT_METADATA.items():
        if cont_code not in existing_by_code:
            node = GeographicRegion(
                level="continent",
                code=cont_code,
                name=cont_name,
                continent_code=cont_code,
                parent_id=world.id,
                center_lat=c_lat,
                center_lng=c_lng,
                source_name=BOUNDARY_SOURCE_NAME,
                source_url=BOUNDARY_SOURCE_URL,
                source_license=BOUNDARY_SOURCE_LICENSE,
                is_synthetic=False,
            )
            db.add(node)
            db.flush()
            existing_by_code[cont_code] = node

    countries = load_natural_earth_countries()
    created_country = False
    for entry in countries:
        iso3 = entry["iso_alpha3"]
        if iso3 in existing_by_code:
            continue
        parent_cont = existing_by_code.get(entry["continent_code"])
        node = GeographicRegion(
            level="country",
            code=iso3,
            name=entry["name"],
            continent_code=entry["continent_code"],
            country_code=iso3,
            iso_alpha2=entry["iso_alpha2"],
            iso_alpha3=iso3,
            parent_id=parent_cont.id if parent_cont else world.id,
            center_lat=entry["center_lat"],
            center_lng=entry["center_lng"],
            bbox_json=json.dumps(entry["bbox"]) if entry["bbox"] else None,
            source_name=BOUNDARY_SOURCE_NAME,
            source_url=BOUNDARY_SOURCE_URL,
            source_license=BOUNDARY_SOURCE_LICENSE,
            is_synthetic=False,
        )
        db.add(node)
        existing_by_code[iso3] = node
        created_country = True

    if created_country:
        db.flush()

    # Attach sample synthetic Nilgiri corridors cleanly to India ('IND') -> flexible Biosphere Reserve -> Corridor nodes
    ind_node = existing_by_code.get("IND")
    if ind_node is not None:
        seed_nodes = [
            (
                "IND-REGION-TNKAKL",
                "admin_region",
                "Tamil Nadu / Karnataka / Kerala",
                "state_cluster",
                ind_node.id,
                11.62,
                76.55,
            ),
            (
                "IND-DIST-NILGIRIS",
                "district",
                "Nilgiris & Chamarajanagar Belt",
                "district",
                None,
                11.62,
                76.55,
            ),
            (
                "IND-PARK-NILGIRI-BR",
                "park_reserve",
                "Nilgiri Biosphere Reserve",
                "biosphere_reserve",
                None,
                11.62,
                76.55,
            ),
        ]
        prev_id = ind_node.id
        for code, level, name, region_type, explicit_parent, lat, lng in seed_nodes:
            if code not in existing_by_code:
                node = GeographicRegion(
                    level=level,
                    code=code,
                    name=name,
                    continent_code="AS",
                    country_code="IND",
                    iso_alpha2="IN",
                    iso_alpha3="IND",
                    admin_region_type=region_type,
                    parent_id=explicit_parent if explicit_parent is not None else prev_id,
                    center_lat=lat,
                    center_lng=lng,
                    source_name="WILDLINK Synthetic Seed Reference",
                    source_license="Synthetic Development Reference",
                    is_synthetic=True,
                )
                db.add(node)
                db.flush()
                existing_by_code[code] = node
            prev_id = existing_by_code[code].id

        park_node = existing_by_code.get("IND-PARK-NILGIRI-BR")
        # Non-destructively assign India / Nilgiri hierarchy on existing synthetic_dev_seed rows with NULL country_code
        seed_segments = list(
            db.scalars(
                select(RoadSegment).where(
                    RoadSegment.data_source == "synthetic_dev_seed",
                    RoadSegment.country_code.is_(None),
                )
            ).all()
        )
        for seg in seed_segments:
            seg.continent_code = "AS"
            seg.country_code = "IND"
            seg.admin_region = "Tamil Nadu / Karnataka / Kerala"
            seg.district_name = "Nilgiris"
            seg.park_name = "Nilgiri Biosphere Reserve"
            if park_node is not None and seg.geographic_region_id is None:
                seg.geographic_region_id = park_node.id

        # Also backfill cameras & detections belonging to those seeded segments when country_code is NULL
        db.flush()
        seg_lookup = {s.id: s for s in db.scalars(select(RoadSegment)).all()}
        for model_cls in (WildlifeIncident, Detection):
            rows = list(db.scalars(select(model_cls).where(model_cls.country_code.is_(None))).all())
            for row in rows:
                seg = seg_lookup.get(row.road_segment_id) if row.road_segment_id else None
                if seg and seg.country_code:
                    row.continent_code = seg.continent_code
                    row.country_code = seg.country_code
                    row.admin_region = row.admin_region or seg.admin_region
                    row.district_name = row.district_name or seg.district_name
                    row.park_name = row.park_name or seg.park_name

    db.commit()


def _telemetry_by_country_and_continent(db: Session) -> tuple[dict[str, dict[str, int]], dict[str, dict[str, int]]]:
    by_country: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_continent: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for seg in db.scalars(select(RoadSegment)).all():
        if seg.country_code:
            by_country[seg.country_code]["road_segment_count"] += 1
        if seg.continent_code:
            by_continent[seg.continent_code]["road_segment_count"] += 1

    for inc in db.scalars(select(WildlifeIncident).where(WildlifeIncident.status != "rejected")).all():
        key = None
        if inc.is_synthetic:
            key = "synthetic_incident_count"
        elif inc.status == "verified":
            key = "verified_incident_count"
        else:
            key = "unverified_incident_count"

        if inc.country_code:
            by_country[inc.country_code][key] += 1
        if inc.continent_code:
            by_continent[inc.continent_code][key] += 1

    for det in db.scalars(select(Detection)).all():
        if det.country_code:
            by_country[det.country_code]["detection_count"] += 1
        if det.continent_code:
            by_continent[det.continent_code]["detection_count"] += 1

    return by_country, by_continent


def list_continents(db: Session) -> list[dict[str, Any]]:
    """Return continent summaries combining Natural Earth counts with actual DB telemetry."""
    countries = load_natural_earth_countries()
    by_country, by_continent = _telemetry_by_country_and_continent(db)

    country_counts: dict[str, int] = defaultdict(int)
    countries_with_corridors: dict[str, set[str]] = defaultdict(set)
    countries_with_verified: dict[str, set[str]] = defaultdict(set)

    for c in countries:
        cc = c["continent_code"]
        country_counts[cc] += 1
        c_stats = by_country.get(c["iso_alpha3"], {})
        if c_stats.get("road_segment_count", 0) > 0:
            countries_with_corridors[cc].add(c["iso_alpha3"])
        if c_stats.get("verified_incident_count", 0) > 0:
            countries_with_verified[cc].add(c["iso_alpha3"])

    results = []
    for code, (name, _, _) in CONTINENT_METADATA.items():
        if code == "AN":
            continue
        stats = by_continent.get(code, {})
        results.append(
            {
                "continent_code": code,
                "name": name,
                "country_count": country_counts.get(code, 0),
                "countries_with_corridors": len(countries_with_corridors.get(code, set())),
                "countries_with_verified_incidents": len(countries_with_verified.get(code, set())),
                "road_segment_count": stats.get("road_segment_count", 0),
                "verified_incident_count": stats.get("verified_incident_count", 0),
                "unverified_incident_count": stats.get("unverified_incident_count", 0),
                "synthetic_incident_count": stats.get("synthetic_incident_count", 0),
                "detection_count": stats.get("detection_count", 0),
            }
        )
    return results


def list_countries(
    db: Session,
    *,
    continent_code: str | None = None,
    has_data_only: bool = False,
    search: str | None = None,
) -> list[dict[str, Any]]:
    """Return ISO 3166-1 countries enriched with actual corridor, incident, and detection counts."""
    countries = load_natural_earth_countries()
    by_country, _ = _telemetry_by_country_and_continent(db)
    norm_cont = continent_code.strip().upper() if continent_code else None
    needle = search.strip().lower() if search and search.strip() else None

    rows: list[dict[str, Any]] = []
    for entry in countries:
        if norm_cont and entry["continent_code"] != norm_cont:
            continue
        if needle and (
            needle not in entry["name"].lower()
            and needle not in entry["iso_alpha3"].lower()
            and (not entry["iso_alpha2"] or needle not in entry["iso_alpha2"].lower())
        ):
            continue
        stats = by_country.get(entry["iso_alpha3"], {})
        total_activity = (
            stats.get("road_segment_count", 0)
            + stats.get("verified_incident_count", 0)
            + stats.get("unverified_incident_count", 0)
            + stats.get("synthetic_incident_count", 0)
            + stats.get("detection_count", 0)
        )
        if has_data_only and total_activity == 0:
            continue
        rows.append(
            {
                "iso_alpha2": entry["iso_alpha2"],
                "iso_alpha3": entry["iso_alpha3"],
                "name": entry["name"],
                "continent_code": entry["continent_code"],
                "continent_name": entry["continent_name"],
                "subregion": entry["subregion"],
                "center_lat": entry["center_lat"],
                "center_lng": entry["center_lng"],
                "bbox": entry["bbox"],
                "road_segment_count": stats.get("road_segment_count", 0),
                "verified_incident_count": stats.get("verified_incident_count", 0),
                "unverified_incident_count": stats.get("unverified_incident_count", 0),
                "synthetic_incident_count": stats.get("synthetic_incident_count", 0),
                "detection_count": stats.get("detection_count", 0),
                "source_name": BOUNDARY_SOURCE_NAME,
                "source_license": BOUNDARY_SOURCE_LICENSE,
            }
        )
    return rows


def get_boundaries_geojson(
    db: Session,
    *,
    continent_code: str | None = None,
    country_code: str | None = None,
) -> dict[str, Any]:
    """Return real Natural Earth country boundary GeoJSON enriched with non-fabricated telemetry counts."""
    countries = load_natural_earth_countries()
    by_country, _ = _telemetry_by_country_and_continent(db)
    norm_cont = continent_code.strip().upper() if continent_code else None
    norm_country = resolve_country_filter(country_code)

    features: list[dict[str, Any]] = []
    for entry in countries:
        if norm_cont and entry["continent_code"] != norm_cont:
            continue
        if norm_country and entry["iso_alpha3"] != norm_country:
            continue
        if not entry["geometry"]:
            continue
        stats = by_country.get(entry["iso_alpha3"], {})
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "iso_alpha3": entry["iso_alpha3"],
                    "iso_alpha2": entry["iso_alpha2"],
                    "name": entry["name"],
                    "continent_code": entry["continent_code"],
                    "continent_name": entry["continent_name"],
                    "subregion": entry["subregion"],
                    "bbox": entry["bbox"],
                    "center_lat": entry["center_lat"],
                    "center_lng": entry["center_lng"],
                    "road_segment_count": stats.get("road_segment_count", 0),
                    "verified_incident_count": stats.get("verified_incident_count", 0),
                    "unverified_incident_count": stats.get("unverified_incident_count", 0),
                    "synthetic_incident_count": stats.get("synthetic_incident_count", 0),
                    "detection_count": stats.get("detection_count", 0),
                    "source_name": BOUNDARY_SOURCE_NAME,
                    "source_license": BOUNDARY_SOURCE_LICENSE,
                },
                "geometry": entry["geometry"],
            }
        )

    return {
        "type": "FeatureCollection",
        "source_name": BOUNDARY_SOURCE_NAME,
        "source_url": BOUNDARY_SOURCE_URL,
        "source_license": BOUNDARY_SOURCE_LICENSE,
        "limitations": BOUNDARY_LIMITATIONS,
        "feature_count": len(features),
        "features": features,
    }


def list_region_nodes(
    db: Session,
    *,
    level: str | None = None,
    continent_code: str | None = None,
    country_code: str | None = None,
    parent_id: int | None = None,
) -> list[dict[str, Any]]:
    """Query persisted nodes in the flexible global geographic hierarchy."""
    stmt = select(GeographicRegion).order_by(GeographicRegion.level, GeographicRegion.name)
    if level:
        stmt = stmt.where(GeographicRegion.level == level.strip().lower())
    if continent_code:
        stmt = stmt.where(GeographicRegion.continent_code == continent_code.strip().upper())
    if country_code:
        stmt = stmt.where(GeographicRegion.country_code == resolve_country_filter(country_code))
    if parent_id is not None:
        stmt = stmt.where(GeographicRegion.parent_id == parent_id)

    rows = list(db.scalars(stmt).all())
    return [
        {
            "id": row.id,
            "level": row.level,
            "code": row.code,
            "name": row.name,
            "continent_code": row.continent_code,
            "country_code": row.country_code,
            "iso_alpha2": row.iso_alpha2,
            "iso_alpha3": row.iso_alpha3,
            "admin_region_type": row.admin_region_type,
            "parent_id": row.parent_id,
            "center_lat": row.center_lat,
            "center_lng": row.center_lng,
            "bbox": json.loads(row.bbox_json) if row.bbox_json else None,
            "source_name": row.source_name,
            "source_url": row.source_url,
            "source_license": row.source_license,
            "is_synthetic": row.is_synthetic,
        }
        for row in rows
    ]


def get_cascading_filter_options(
    db: Session,
    *,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    district_name: str | None = None,
    park_name: str | None = None,
) -> dict[str, Any]:
    """Return cascading global filter dropdown options backed solely by real DB + reference data."""
    norm_cont = continent_code.strip().upper() if continent_code else None
    norm_country = resolve_country_filter(country_code)

    continents = [
        {"code": code, "name": name}
        for code, (name, _, _) in CONTINENT_METADATA.items()
        if code != "AN"
    ]

    countries_all = list_countries(db, continent_code=norm_cont)
    countries = [
        {
            "iso_alpha3": c["iso_alpha3"],
            "iso_alpha2": c["iso_alpha2"],
            "name": c["name"],
            "continent_code": c["continent_code"],
            "has_telemetry": (
                c["road_segment_count"]
                + c["verified_incident_count"]
                + c["unverified_incident_count"]
                + c["synthetic_incident_count"]
                + c["detection_count"]
            )
            > 0,
        }
        for c in countries_all
    ]

    segments = list(db.scalars(select(RoadSegment)).all())
    incidents = list(db.scalars(select(WildlifeIncident).where(WildlifeIncident.status != "rejected")).all())
    detections = list(db.scalars(select(Detection)).all())

    def _matches_scope(rec: Any) -> bool:
        if norm_cont and getattr(rec, "continent_code", None) != norm_cont:
            return False
        if norm_country and getattr(rec, "country_code", None) != norm_country:
            return False
        return True

    admin_set: set[str] = set()
    district_set: set[str] = set()
    park_set: set[str] = set()
    corridors_list: list[dict[str, Any]] = []

    for rec in [*segments, *incidents, *detections]:
        if not _matches_scope(rec):
            continue
        reg = getattr(rec, "admin_region", None)
        dist = getattr(rec, "district_name", None)
        park = getattr(rec, "park_name", None)
        if reg:
            admin_set.add(reg)
        if dist and (not admin_region or reg == admin_region):
            district_set.add(dist)
        if park and (not admin_region or reg == admin_region) and (not district_name or dist == district_name):
            park_set.add(park)

    for seg in segments:
        if not _matches_scope(seg):
            continue
        if admin_region and seg.admin_region != admin_region:
            continue
        if district_name and seg.district_name != district_name:
            continue
        if park_name and seg.park_name != park_name:
            continue
        corridors_list.append(
            {
                "id": seg.id,
                "code": seg.code,
                "corridor_name": seg.corridor_name,
                "segment_name": seg.name,
                "country_code": seg.country_code,
            }
        )

    observed_species: set[str] = {inc.species for inc in incidents if inc.species} | {
        det.species for det in detections if det.species
    }
    species_options = [
        {
            "species_code": s.species_code,
            "common_name": s.common_name,
            "continents": list(s.continents),
            "yolo_coco_supported": s.yolo_coco_supported,
            "observed_in_db": s.species_code in observed_species,
        }
        for s in GLOBAL_SPECIES_CATALOGUE
        if not norm_cont or norm_cont in s.continents
    ]
    catalog_codes = {s.species_code for s in GLOBAL_SPECIES_CATALOGUE}
    for sp in sorted(observed_species - catalog_codes):
        species_options.append(
            {
                "species_code": sp,
                "common_name": sp.replace("_", " ").title(),
                "continents": [],
                "yolo_coco_supported": False,
                "observed_in_db": True,
            }
        )

    return {
        "continents": continents,
        "countries": countries,
        "admin_regions": [{"name": item} for item in sorted(admin_set)],
        "districts": [{"name": item} for item in sorted(district_set)],
        "parks": [{"name": item} for item in sorted(park_set)],
        "corridors": corridors_list,
        "species": species_options,
    }


def get_global_coverage_summary(db: Session) -> dict[str, Any]:
    """Return honest global coverage metrics clearly separating real verified vs synthetic records."""
    countries = load_natural_earth_countries()
    segments = list(db.scalars(select(RoadSegment)).all())
    incidents = list(db.scalars(select(WildlifeIncident).where(WildlifeIncident.status != "rejected")).all())
    detections = list(db.scalars(select(Detection)).all())

    corridor_countries = {s.country_code for s in segments if s.country_code}
    corridor_continents = {s.continent_code for s in segments if s.continent_code}
    verified_real_countries = {
        i.country_code for i in incidents if i.country_code and i.status == "verified" and not i.is_synthetic
    }
    unverified_countries = {
        i.country_code for i in incidents if i.country_code and i.status != "verified" and not i.is_synthetic
    }
    detection_countries = {d.country_code for d in detections if d.country_code}

    synthetic_only_countries = {
        s.country_code for s in segments if s.country_code and s.is_synthetic
    } - verified_real_countries

    return {
        "total_reference_countries": len(countries),
        "countries_with_corridors": len(corridor_countries),
        "countries_with_real_verified_incidents": len(verified_real_countries),
        "countries_with_unverified_reports": len(unverified_countries),
        "countries_with_detections": len(detection_countries),
        "countries_synthetic_only": len(synthetic_only_countries),
        "continents_with_corridors": len(corridor_continents),
        "total_road_segments": len(segments),
        "synthetic_road_segments": sum(1 for s in segments if s.is_synthetic),
        "real_road_segments": sum(1 for s in segments if not s.is_synthetic),
        "verified_real_incidents": sum(
            1 for i in incidents if i.status == "verified" and not i.is_synthetic
        ),
        "unverified_real_reports": sum(
            1 for i in incidents if i.status != "verified" and not i.is_synthetic
        ),
        "synthetic_incidents": sum(1 for i in incidents if i.is_synthetic),
        "total_detections": len(detections),
        "boundary_source_name": BOUNDARY_SOURCE_NAME,
        "boundary_source_license": BOUNDARY_SOURCE_LICENSE,
        "coverage_limitations": [
            "Bundled corridors, cameras, and sample detections belong to the labelled synthetic development seed unless real regional corridors/incidents have been submitted or lawfully imported.",
            "Global predictions and coverage metrics cannot generalize beyond regions with actual verified incident and traffic telemetry.",
        ],
    }


def apply_global_filters_to_records(
    records: list[Any],
    *,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    district_name: str | None = None,
    park_name: str | None = None,
    corridor_name: str | None = None,
    bbox: str | None = None,
    segment_lookup: dict[int, RoadSegment] | None = None,
) -> list[Any]:
    """Apply consistent global spatial/hierarchical filters across segments, incidents, detections, or risks."""
    norm_cont = continent_code.strip().upper() if continent_code else None
    norm_country = resolve_country_filter(country_code)
    parsed_bbox: tuple[float, float, float, float] | None = None
    if bbox and bbox.strip():
        parts = [p.strip() for p in bbox.split(",")]
        if len(parts) != 4:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="bbox must contain 4 comma-separated floats: min_lng,min_lat,max_lng,max_lat",
            )
        try:
            min_lng, min_lat, max_lng, max_lat = (float(x) for x in parts)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="bbox coordinates must be numeric floats.",
            ) from exc
        if min_lng > max_lng or min_lat > max_lat:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="bbox minimum coordinates must not exceed maximum coordinates.",
            )
        parsed_bbox = (min_lng, min_lat, max_lng, max_lat)

    filtered: list[Any] = []
    for rec in records:
        seg = None
        if segment_lookup and getattr(rec, "road_segment_id", None):
            seg = segment_lookup.get(rec.road_segment_id)

        rec_cont = getattr(rec, "continent_code", None) or (seg.continent_code if seg else None)
        rec_country = getattr(rec, "country_code", None) or (seg.country_code if seg else None)
        rec_reg = getattr(rec, "admin_region", None) or (seg.admin_region if seg else None)
        rec_dist = getattr(rec, "district_name", None) or (seg.district_name if seg else None)
        rec_park = getattr(rec, "park_name", None) or (seg.park_name if seg else None)
        rec_corr = getattr(rec, "corridor_name", None) or (seg.corridor_name if seg else None)

        if norm_cont and rec_cont != norm_cont:
            continue
        if norm_country and rec_country != norm_country:
            continue
        if admin_region and (not rec_reg or admin_region.strip().lower() not in rec_reg.lower()):
            continue
        if district_name and (not rec_dist or district_name.strip().lower() not in rec_dist.lower()):
            continue
        if park_name and (not rec_park or park_name.strip().lower() not in rec_park.lower()):
            continue
        if corridor_name and (not rec_corr or corridor_name.strip().lower() not in rec_corr.lower()):
            continue

        if parsed_bbox is not None:
            min_lng, min_lat, max_lng, max_lat = parsed_bbox
            lat = getattr(rec, "latitude", None)
            lng = getattr(rec, "longitude", None)
            if lat is None and hasattr(rec, "start_lat"):
                lat = (rec.start_lat + rec.end_lat) / 2.0
                lng = (rec.start_lng + rec.end_lng) / 2.0
            if lat is None or lng is None:
                continue
            if not (min_lat <= lat <= max_lat and min_lng <= lng <= max_lng):
                continue

        filtered.append(rec)

    return filtered
