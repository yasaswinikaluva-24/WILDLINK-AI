"""API routes for lawful external dataset registry and dry-run/structured import pipelines."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.geography import (
    DatasetImportValidationRequest,
    DatasetImportValidationResponse,
    DatasetSourceRead,
)
from app.services.importer_service import import_structured_incidents, list_dataset_sources

router = APIRouter(prefix="/integrations", tags=["Data Integrations & Sources"])


@router.get("/sources", response_model=list[DatasetSourceRead])
def get_registered_sources(db: Session = Depends(get_db)) -> list:
    """List bundled and external connector interfaces with license, provenance, and limitations."""
    return list_dataset_sources(db)


@router.post(
    "/incidents/import",
    response_model=DatasetImportValidationResponse,
    status_code=status.HTTP_200_OK,
)
def run_incident_dataset_import(
    payload: DatasetImportValidationRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Validate (dry-run) or ingest lawful external incident records preserving license and provenance."""
    return import_structured_incidents(
        db,
        source_key=payload.source_key,
        source_url=payload.source_url,
        license_name=payload.license_name,
        license_confirmed=payload.license_confirmed,
        dry_run=payload.dry_run,
        verify_as_official=payload.verify_as_official,
        imported_by=payload.imported_by,
        records=payload.records,
    )
