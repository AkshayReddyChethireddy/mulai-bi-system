"""SQLAlchemy ORM models and database engine setup."""

import logging
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    Numeric,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)

def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ── Engine / session factory ──────────────────────────────────────────────────

settings = get_settings()

db_url = settings.database_url
if db_url.startswith("sqlite"):
    logger.info("Using SQLite database at %s", db_url)
    engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False},
    )
else:
    try:
        from urllib.parse import urlparse
        try:
            parsed = urlparse(db_url)
            host_info = parsed.netloc.split("@")[-1] if "@" in parsed.netloc else parsed.netloc
        except Exception:
            host_info = f"{settings.postgres_host}:{settings.postgres_port}"
            
        logger.info("Connecting to PostgreSQL at %s...", host_info)
        # Try creating PostgreSQL engine
        engine = create_engine(
            db_url,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
            connect_args={"connect_timeout": 3},  # short timeout to fail fast if unreachable
        )
        # Force a quick connection test to see if PG is actually reachable
        with engine.connect() as conn:
            pass
        logger.info("Successfully connected to PostgreSQL database.")
    except Exception as exc:
        if settings.app_env == "production":
            logger.critical("PostgreSQL connection failed in production! Fail-fast triggered. Exception: %s", exc)
            raise exc

        # Fallback to local SQLite database in development/test
        logger.warning(
            "PostgreSQL connection failed (%s). Falling back to local SQLite database 'mulai_fallback.db' for development/testing.",
            exc
        )
        db_url = "sqlite:///mulai_fallback.db"
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
        )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Session:  # type: ignore[return]
    """FastAPI dependency that yields a DB session and closes it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── ORM Base ──────────────────────────────────────────────────────────────────

class Base(DeclarativeBase):
    pass


# ── Tables ────────────────────────────────────────────────────────────────────

class SalesRecord(Base):
    """One row per line-item inside an ingested sales report."""

    __tablename__ = "sales_records"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(String(64), index=True, nullable=False)   # UUID of the ingest run
    transaction_date = Column(String(32), nullable=True)          # ISO-8601 string from the doc
    item_name = Column(String(256), nullable=False)
    quantity = Column(Integer, nullable=True)
    unit_price = Column(Numeric(12, 2), nullable=True)
    total_cash = Column(Numeric(12, 2), nullable=True)
    currency = Column(String(8), default="USD")
    created_at = Column(DateTime(timezone=True), default=_utcnow)


class IngestionRun(Base):
    """Audit log: one row per /ingest call."""

    __tablename__ = "ingestion_runs"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(String(64), unique=True, index=True, nullable=False)
    filename = Column(String(512), nullable=True)
    raw_text = Column(Text, nullable=True)          # extracted text stored for audit
    status = Column(String(32), default="pending")  # pending | success | failed
    error_message = Column(Text, nullable=True)
    analyst_summary = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
