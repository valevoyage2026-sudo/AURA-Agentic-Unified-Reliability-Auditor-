"""
Database Session Management for AURA Audit Store.
Uses PostgreSQL via SQLAlchemy with SQLite in-memory fallback for local testing environments.
"""

import logging
from typing import Generator
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.pool import StaticPool
from app.core.config import settings

logger = logging.getLogger(__name__)

Base = declarative_base()


def get_engine():
    """
    Creates SQLAlchemy engine, falling back to SQLite if PostgreSQL is unavailable.
    """
    db_url = settings.DATABASE_URL
    try:
        if db_url.startswith("postgresql"):
            eng = create_engine(db_url, pool_pre_ping=True)
            with eng.connect():
                pass
            return eng
    except Exception as e:
        if settings.ENVIRONMENT.lower() == "production":
            raise RuntimeError(f"PostgreSQL is required in production but unreachable: {e}") from e
        logger.warning(f"PostgreSQL connection failed ({e}); falling back to SQLite in-memory database.")

    # SQLite fallback with StaticPool so in-memory DB is preserved across sessions
    fallback_url = "sqlite:///:memory:"
    eng = create_engine(
        fallback_url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    return eng


engine = get_engine()
# False means audits live only in memory and are lost on restart (development fallback).
PERSISTENT = engine.dialect.name != "sqlite"
Base.metadata.create_all(bind=engine)


def ensure_columns(eng=None) -> None:
    """
    create_all() never alters existing tables. Add any model column that is missing from
    an existing table (only columns that are nullable or have a server default).
    """
    eng = eng or engine
    insp = inspect(eng)
    with eng.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                if not col.nullable and col.server_default is None:
                    logger.warning(f"Cannot auto-add NOT NULL column {table.name}.{col.name}; migrate manually.")
                    continue
                ddl = f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(eng.dialect)}"
                if col.server_default is not None:
                    ddl += f" DEFAULT '{col.server_default.arg}'"
                if not col.nullable:
                    ddl += " NOT NULL"
                conn.execute(text(ddl))
                logger.info(f"Added missing column {table.name}.{col.name}")


try:
    ensure_columns()
except Exception as _err:
    logger.warning(f"Column check skipped: {_err}")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI Dependency for database sessions.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initializes database schema and tables."""
    try:
        Base.metadata.create_all(bind=engine)
        ensure_columns()
        logger.info("Database tables initialized successfully.")
    except Exception as err:
        logger.warning(f"Database table initialization warning: {err}")
