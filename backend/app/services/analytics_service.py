"""Geospatial analysis and dashboard summary service for wildlife incidents."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.feature_builder import derive_time_of_day, haversine_km
from app.config import settings
from app.models.incident import WildlifeIncident
from app.models.road_segment import RoadSegment
from app.schemas.incident import (
    AnalyticsSummaryResponse,
    GeospatialHotspotsResponse,
    HotspotCluster,
    IncidentTrendBucket,
    IncidentTrendsResponse,
    SegmentIncidentCount,
    SpeciesDistributionItem,
)
from app.services.geography_service import apply_global_filters_to_records
from app.services.incident_service import ensure_utc

ANALYTICS_LIMITATIONS: list[str] = [
    "Historical hotspot clusters summarize past reported coordinates and do NOT prove or guarantee future collision risk.",
    "Unverified community reports are excluded from verified counts and risk updates unless explicitly requested.",
    "Synthetic development/test records are tracked separately via is_synthetic flags.",
    "Global coverage reflects only ingested corridors and reports; empty regions indicate absent telemetry, not zero wildlife risk.",
]


def _filter_incidents(
    incidents: list[WildlifeIncident],
    *,
    include_unverified: bool,
    include_synthetic: bool,
    species: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> list[WildlifeIncident]:
    filtered: list[WildlifeIncident] = []
    norm_species = species.strip().lower().replace(" ", "_") if species and species.strip() else None
    dt_from = ensure_utc(date_from) if date_from else None
    dt_to = ensure_utc(date_to) if date_to else None
    for inc in incidents:
        if not include_synthetic and inc.is_synthetic:
            continue
        if not include_unverified and inc.status != "verified":
            continue
        if norm_species and inc.species.lower() != norm_species:
            continue
        inc_dt = ensure_utc(inc.incident_at)
        if dt_from and inc_dt < dt_from:
            continue
        if dt_to and inc_dt > dt_to:
            continue
        filtered.append(inc)
    return filtered


def _nearest_segment(
    lat: float,
    lng: float,
    segments: list[RoadSegment],
) -> tuple[int | None, str | None]:
    if not segments:
        return None, None
    best_seg: RoadSegment | None = None
    best_dist = float("inf")
    for seg in segments:
        mid_lat = (seg.start_lat + seg.end_lat) / 2.0
        mid_lng = (seg.start_lng + seg.end_lng) / 2.0
        dist = haversine_km(lat, lng, mid_lat, mid_lng)
        if dist < best_dist:
            best_dist = dist
            best_seg = seg
    return (best_seg.id, best_seg.code) if best_seg else (None, None)


def compute_segment_incident_counts(
    segments: list[RoadSegment],
    incidents: list[WildlifeIncident],
) -> list[SegmentIncidentCount]:
    """Compute incident totals and verification breakdowns for every monitored road segment."""
    by_segment: dict[int, list[WildlifeIncident]] = defaultdict(list)
    for inc in incidents:
        if inc.road_segment_id is not None:
            by_segment[inc.road_segment_id].append(inc)

    rows: list[SegmentIncidentCount] = []
    for seg in segments:
        seg_incidents = by_segment.get(seg.id, [])
        verified = [i for i in seg_incidents if i.status == "verified"]
        confirmed_verified = [
            i for i in verified if i.incident_type == "confirmed_collision"
        ]
        pending_or_unverified = [
            i for i in seg_incidents if i.status in {"submitted", "under_review"}
        ]
        synthetic = [i for i in seg_incidents if i.is_synthetic]
        rows.append(
            SegmentIncidentCount(
                road_segment_id=seg.id,
                code=seg.code,
                name=seg.name,
                corridor_name=seg.corridor_name,
                continent_code=seg.continent_code,
                country_code=seg.country_code,
                admin_region=seg.admin_region,
                geometry=json.loads(seg.geometry_json),
                total_incidents=len(seg_incidents),
                verified_incidents=len(verified),
                confirmed_collisions_verified=len(confirmed_verified),
                unverified_or_pending=len(pending_or_unverified),
                synthetic_incidents=len(synthetic),
                baseline_historical_count=seg.historical_incident_count,
            )
        )
    return rows


def compute_species_distribution(
    incidents: list[WildlifeIncident],
) -> list[SpeciesDistributionItem]:
    """Aggregate incident and animal counts by species."""
    grouped: dict[str, list[WildlifeIncident]] = defaultdict(list)
    for inc in incidents:
        grouped[inc.species].append(inc)

    items = [
        SpeciesDistributionItem(
            species=species,
            incident_count=len(group),
            total_animals=sum(i.animal_count for i in group),
            verified_count=sum(1 for i in group if i.status == "verified"),
            confirmed_collision_count=sum(
                1
                for i in group
                if i.status == "verified" and i.incident_type == "confirmed_collision"
            ),
        )
        for species, group in grouped.items()
    ]
    items.sort(key=lambda item: (item.incident_count, item.total_animals), reverse=True)
    return items


def compute_hotspot_clusters(
    incidents: list[WildlifeIncident],
    segments: list[RoadSegment],
    *,
    radius_meters: float,
) -> list[HotspotCluster]:
    """Group geospatial incident coordinates into proximity-based historical hotspot clusters."""
    if not incidents:
        return []

    ordered = sorted(incidents, key=lambda inc: ensure_utc(inc.incident_at))
    clusters: list[list[WildlifeIncident]] = []

    for inc in ordered:
        assigned = False
        for cluster in clusters:
            center_lat = sum(item.latitude for item in cluster) / len(cluster)
            center_lng = sum(item.longitude for item in cluster) / len(cluster)
            dist_m = haversine_km(inc.latitude, inc.longitude, center_lat, center_lng) * 1000.0
            if dist_m <= radius_meters:
                cluster.append(inc)
                assigned = True
                break
        if not assigned:
            clusters.append([inc])

    hotspot_models: list[HotspotCluster] = []
    for idx, cluster in enumerate(clusters, start=1):
        center_lat = round(sum(item.latitude for item in cluster) / len(cluster), 6)
        center_lng = round(sum(item.longitude for item in cluster) / len(cluster), 6)
        species_counts: dict[str, int] = defaultdict(int)
        for item in cluster:
            species_counts[item.species] += 1

        seg_id, seg_code = _nearest_segment(center_lat, center_lng, segments)
        verified_count = sum(1 for item in cluster if item.status == "verified")
        confirmed_count = sum(
            1
            for item in cluster
            if item.status == "verified" and item.incident_type == "confirmed_collision"
        )
        contains_synthetic = any(item.is_synthetic for item in cluster)

        hotspot_models.append(
            HotspotCluster(
                cluster_id=idx,
                center_lat=center_lat,
                center_lng=center_lng,
                radius_meters=radius_meters,
                incident_count=len(cluster),
                verified_count=verified_count,
                confirmed_collision_count=confirmed_count,
                species_breakdown=dict(species_counts),
                nearest_road_segment_id=seg_id,
                nearest_road_segment_code=seg_code,
                contains_synthetic_data=contains_synthetic,
                hotspot_note=(
                    "Historical cluster of reported locations; reflects past records only."
                ),
            )
        )

    hotspot_models.sort(
        key=lambda h: (h.confirmed_collision_count, h.verified_count, h.incident_count),
        reverse=True,
    )
    return hotspot_models


def _bucket_label(dt: datetime, granularity: str) -> str:
    utc_dt = ensure_utc(dt)
    if granularity == "day":
        return utc_dt.strftime("%Y-%m-%d")
    if granularity == "week":
        iso_year, iso_week, _ = utc_dt.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"
    return utc_dt.strftime("%Y-%m")


def compute_trend_buckets(
    incidents: list[WildlifeIncident],
    *,
    granularity: str = "day",
) -> tuple[list[IncidentTrendBucket], dict[str, int]]:
    """Aggregate incident trends over time and lighting windows."""
    buckets: dict[str, list[WildlifeIncident]] = defaultdict(list)
    tod_counts: dict[str, int] = {"dawn": 0, "day": 0, "dusk": 0, "night": 0}

    for inc in incidents:
        key = _bucket_label(inc.incident_at, granularity)
        buckets[key].append(inc)
        tod = derive_time_of_day(ensure_utc(inc.incident_at)) or "night"
        tod_counts[tod] = tod_counts.get(tod, 0) + 1

    trends = [
        IncidentTrendBucket(
            period=period,
            total_incidents=len(group),
            verified_incidents=sum(1 for i in group if i.status == "verified"),
            confirmed_collisions=sum(
                1 for i in group if i.incident_type == "confirmed_collision"
            ),
            sightings_and_detections=sum(
                1
                for i in group
                if i.incident_type in {"wildlife_sighting", "roadside_detection"}
            ),
        )
        for period, group in sorted(buckets.items(), key=lambda pair: pair[0])
    ]
    return trends, tod_counts


def get_geospatial_hotspots(
    db: Session,
    *,
    include_unverified: bool = False,
    include_synthetic: bool = True,
    radius_meters: float | None = None,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    district_name: str | None = None,
    park_name: str | None = None,
    species: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    bbox: str | None = None,
) -> GeospatialHotspotsResponse:
    """Return road-segment incident breakdowns and historical spatial hotspot clusters."""
    all_segments = list(db.scalars(select(RoadSegment).order_by(RoadSegment.id)).all())
    segment_lookup = {s.id: s for s in all_segments}
    segments = apply_global_filters_to_records(
        all_segments,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        bbox=bbox,
    )
    all_incidents = list(
        db.scalars(select(WildlifeIncident).where(WildlifeIncident.status != "rejected")).all()
    )
    geo_incidents = apply_global_filters_to_records(
        all_incidents,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        bbox=bbox,
        segment_lookup=segment_lookup,
    )
    filtered = _filter_incidents(
        geo_incidents,
        include_unverified=include_unverified,
        include_synthetic=include_synthetic,
        species=species,
        date_from=date_from,
        date_to=date_to,
    )
    cluster_radius = (
        radius_meters
        if radius_meters is not None
        else settings.hotspot_cluster_radius_meters
    )

    return GeospatialHotspotsResponse(
        include_unverified=include_unverified,
        include_synthetic=include_synthetic,
        cluster_radius_meters=cluster_radius,
        segment_counts=compute_segment_incident_counts(
            segments,
            [i for i in geo_incidents if include_synthetic or not i.is_synthetic],
        ),
        hotspots=compute_hotspot_clusters(filtered, segments, radius_meters=cluster_radius),
        limitations=list(ANALYTICS_LIMITATIONS),
    )


def get_incident_trends(
    db: Session,
    *,
    granularity: str = "day",
    include_unverified: bool = False,
    include_synthetic: bool = True,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    district_name: str | None = None,
    park_name: str | None = None,
    species: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    bbox: str | None = None,
) -> IncidentTrendsResponse:
    """Return incident time trends, lighting windows, and species distribution."""
    all_segments = list(db.scalars(select(RoadSegment)).all())
    segment_lookup = {s.id: s for s in all_segments}
    all_incidents = list(
        db.scalars(select(WildlifeIncident).where(WildlifeIncident.status != "rejected")).all()
    )
    geo_incidents = apply_global_filters_to_records(
        all_incidents,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        bbox=bbox,
        segment_lookup=segment_lookup,
    )
    filtered = _filter_incidents(
        geo_incidents,
        include_unverified=include_unverified,
        include_synthetic=include_synthetic,
        species=species,
        date_from=date_from,
        date_to=date_to,
    )
    trends, tod_counts = compute_trend_buckets(filtered, granularity=granularity)

    return IncidentTrendsResponse(
        granularity=granularity,  # type: ignore[arg-type]
        include_unverified=include_unverified,
        include_synthetic=include_synthetic,
        trends=trends,
        time_of_day_distribution=tod_counts,
        species_distribution=compute_species_distribution(filtered),
        limitations=list(ANALYTICS_LIMITATIONS),
    )


def get_analytics_summary(
    db: Session,
    *,
    include_synthetic: bool = True,
    continent_code: str | None = None,
    country_code: str | None = None,
    admin_region: str | None = None,
    district_name: str | None = None,
    park_name: str | None = None,
    species: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    bbox: str | None = None,
) -> AnalyticsSummaryResponse:
    """Generate a comprehensive analytical summary for dashboard visualization."""
    all_segments = list(db.scalars(select(RoadSegment).order_by(RoadSegment.id)).all())
    segment_lookup = {s.id: s for s in all_segments}
    segments = apply_global_filters_to_records(
        all_segments,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        bbox=bbox,
    )
    all_incidents = list(db.scalars(select(WildlifeIncident)).all())
    geo_incidents = apply_global_filters_to_records(
        all_incidents,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
        bbox=bbox,
        segment_lookup=segment_lookup,
    )
    scoped = _filter_incidents(
        geo_incidents,
        include_unverified=True,
        include_synthetic=include_synthetic,
        species=species,
        date_from=date_from,
        date_to=date_to,
    )

    status_breakdown: dict[str, int] = {
        "submitted": 0,
        "under_review": 0,
        "verified": 0,
        "rejected": 0,
    }
    type_breakdown: dict[str, int] = {
        "confirmed_collision": 0,
        "wildlife_sighting": 0,
        "roadside_detection": 0,
        "unverified_community_report": 0,
    }
    for inc in scoped:
        status_breakdown[inc.status] = status_breakdown.get(inc.status, 0) + 1
        type_breakdown[inc.incident_type] = type_breakdown.get(inc.incident_type, 0) + 1

    verified_only = [i for i in scoped if i.status == "verified"]
    hotspots = compute_hotspot_clusters(
        verified_only,
        segments,
        radius_meters=settings.hotspot_cluster_radius_meters,
    )
    trends, _ = compute_trend_buckets([i for i in scoped if i.status != "rejected"], granularity="day")

    countries_set = {s.country_code for s in segments if s.country_code} | {
        i.country_code for i in scoped if i.country_code
    }
    continents_set = {s.continent_code for s in segments if s.continent_code} | {
        i.continent_code for i in scoped if i.continent_code
    }

    return AnalyticsSummaryResponse(
        total_incidents=len(scoped),
        real_incidents=sum(1 for i in scoped if not i.is_synthetic),
        synthetic_incidents=sum(1 for i in scoped if i.is_synthetic),
        flagged_duplicates=sum(1 for i in scoped if i.is_flagged_duplicate),
        status_breakdown=status_breakdown,
        incident_type_breakdown=type_breakdown,
        road_segment_counts=compute_segment_incident_counts(segments, scoped),
        species_distribution=compute_species_distribution(
            [i for i in scoped if i.status != "rejected"]
        ),
        top_hotspots=hotspots[:10],
        recent_trends=trends[-30:],
        countries_covered=len(countries_set),
        continents_covered=len(continents_set),
        verified_real_incidents=sum(
            1 for i in scoped if i.status == "verified" and not i.is_synthetic
        ),
        unverified_incidents=sum(1 for i in scoped if i.status in {"submitted", "under_review"}),
        limitations=list(ANALYTICS_LIMITATIONS),
    )
