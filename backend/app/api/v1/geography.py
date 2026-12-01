"""API routes for global geographic hierarchy, ISO country boundaries, coverage indicators, and species catalogue."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.geography import (
    BoundaryFeatureCollectionResponse,
    CascadingFilterOptionsResponse,
    ContinentSummaryRead,
    CountrySummaryRead,
    GeographicRegionRead,
    GlobalCoverageResponse,
    SpeciesCatalogueResponse,
)
from app.services.geography_service import (
    get_boundaries_geojson,
    get_cascading_filter_options,
    get_global_coverage_summary,
    list_continents,
    list_countries,
    list_region_nodes,
)
from app.services.species_catalogue import list_species_catalogue

router = APIRouter(tags=["Global Geography & Species"])


@router.get("/geography/continents", response_model=list[ContinentSummaryRead])
def get_continents(db: Session = Depends(get_db)) -> list[dict]:
    """Return continent-level coverage and telemetry summaries."""
    return list_continents(db)


@router.get("/geography/countries", response_model=list[CountrySummaryRead])
def get_countries(
    continent_code: str | None = Query(default=None, max_length=8),
    has_data_only: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Return ISO 3166-1 countries with telemetry coverage and Natural Earth attribution."""
    return list_countries(
        db,
        continent_code=continent_code,
        has_data_only=has_data_only,
        search=search,
    )


@router.get("/geography/regions", response_model=list[GeographicRegionRead])
def get_regions(
    level: str | None = Query(default=None, max_length=32),
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    parent_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Return flexible geographic hierarchy nodes (world -> continent -> country -> admin_region -> district -> park)."""
    return list_region_nodes(
        db,
        level=level,
        continent_code=continent_code,
        country_code=country_code,
        parent_id=parent_id,
    )


@router.get("/geography/filters", response_model=CascadingFilterOptionsResponse)
def get_cascading_filters(
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    admin_region: str | None = Query(default=None, max_length=120),
    district_name: str | None = Query(default=None, max_length=120),
    park_name: str | None = Query(default=None, max_length=150),
    db: Session = Depends(get_db),
) -> dict:
    """Return cascading global filter options backed exclusively by persisted DB and reference records."""
    return get_cascading_filter_options(
        db,
        continent_code=continent_code,
        country_code=country_code,
        admin_region=admin_region,
        district_name=district_name,
        park_name=park_name,
    )


@router.get("/geography/coverage", response_model=GlobalCoverageResponse)
def get_global_coverage(db: Session = Depends(get_db)) -> dict:
    """Return honest global data coverage indicators separating verified, unverified, and synthetic records."""
    return get_global_coverage_summary(db)


@router.get("/geography/boundaries", response_model=BoundaryFeatureCollectionResponse)
def get_country_boundaries(
    continent_code: str | None = Query(default=None, max_length=8),
    country_code: str | None = Query(default=None, max_length=8),
    db: Session = Depends(get_db),
) -> dict:
    """Serve Natural Earth 1:110m GeoJSON country boundaries with license and telemetry coverage metadata."""
    return get_boundaries_geojson(
        db,
        continent_code=continent_code,
        country_code=country_code,
    )


@router.get("/species", response_model=SpeciesCatalogueResponse)
def get_global_species_catalogue(
    continent_code: str | None = Query(default=None, max_length=8),
    yolo_coco_supported: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=80),
) -> dict:
    """Return globally extensible regional wildlife species catalogue with honest YOLO COCO limitations."""
    return list_species_catalogue(
        continent_code=continent_code,
        yolo_coco_supported=yolo_coco_supported,
        search=search,
    )
