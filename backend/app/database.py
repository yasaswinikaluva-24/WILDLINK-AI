"""Database connectivity (SQLite dev / PostgreSQL production) and session management."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def normalize_database_url(database_url: str) -> str:
    """Normalize PostgreSQL URLs to use the psycopg v3 SQLAlchemy driver."""
    url = database_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+psycopg" not in url.split("://", 1)[0]:
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def validate_production_database_url(
    database_url: str,
    *,
    is_production: bool,
    allow_sqlite: bool = False,
) -> str:
    """Reject ephemeral local SQLite in production unless explicitly overridden."""
    normalized = normalize_database_url(database_url)
    if is_production and normalized.startswith("sqlite") and not allow_sqlite:
        raise ValueError(
            "ENVIRONMENT=production requires an external PostgreSQL DATABASE_URL "
            "(Neon, Supabase, or Render PostgreSQL). Local SQLite storage is ephemeral; "
            "configure DATABASE_URL or explicitly set ALLOW_SQLITE_IN_PRODUCTION=true for local container tests."
        )
    return normalized


def _ensure_sqlite_directory(database_url: str) -> None:
    """Ensure the parent directory for a file-based SQLite database exists."""
    prefix = "sqlite:///"
    if database_url.startswith(prefix) and not database_url.endswith(":memory:"):
        db_path = Path(database_url[len(prefix) :])
        db_path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine for SQLite or managed PostgreSQL."""
    url = normalize_database_url(database_url or settings.database_url)
    _ensure_sqlite_directory(url)

    if url.startswith("sqlite"):
        db_engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(db_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return db_engine

    # Production PostgreSQL pool tuning (Neon / Supabase / Render compatible)
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and close it cleanly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_GLOBAL_COLUMN_MIGRATIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "road_segments": (
        ("continent_code", "VARCHAR(8)"),
        ("country_code", "VARCHAR(8)"),
        ("admin_region", "VARCHAR(120)"),
        ("district_name", "VARCHAR(120)"),
        ("park_name", "VARCHAR(150)"),
        ("geographic_region_id", "INTEGER"),
    ),
    "wildlife_incidents": (
        ("continent_code", "VARCHAR(8)"),
        ("country_code", "VARCHAR(8)"),
        ("admin_region", "VARCHAR(120)"),
        ("district_name", "VARCHAR(120)"),
        ("park_name", "VARCHAR(150)"),
        ("geographic_region_id", "INTEGER"),
        ("provenance_url", "VARCHAR(400)"),
        ("data_license", "VARCHAR(120)"),
    ),
    "cameras": (
        ("continent_code", "VARCHAR(8)"),
        ("country_code", "VARCHAR(8)"),
        ("admin_region", "VARCHAR(120)"),
        ("district_name", "VARCHAR(120)"),
        ("park_name", "VARCHAR(150)"),
    ),
    "detections": (
        ("continent_code", "VARCHAR(8)"),
        ("country_code", "VARCHAR(8)"),
        ("admin_region", "VARCHAR(120)"),
        ("district_name", "VARCHAR(120)"),
        ("park_name", "VARCHAR(150)"),
    ),
}


def _ensure_global_columns(target_engine: Engine) -> None:
    """Idempotently add nullable global hierarchy columns to pre-existing tables."""
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())
    with target_engine.begin() as conn:
        for table_name, columns in _GLOBAL_COLUMN_MIGRATIONS.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_type in columns:
                if col_name not in existing_cols:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                    )


def init_db(target_engine: Engine | None = None) -> None:
    """Non-destructively create missing database tables and global hierarchy columns."""
    import app.models  # noqa: F401

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine, checkfirst=True)
    _ensure_global_columns(active_engine)
