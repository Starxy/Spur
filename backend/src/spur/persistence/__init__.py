"""PostgreSQL is the only source of persisted state."""

import os

from sqlalchemy import Engine, create_engine, make_url, text


def database_url() -> str:
    value = os.getenv("SPUR_DATABASE_URL")
    if not value:
        raise RuntimeError("SPUR_DATABASE_URL is required")
    return value


def make_engine(url: str) -> Engine:
    if make_url(url).drivername != "postgresql+psycopg":
        raise RuntimeError("Spur requires postgresql+psycopg")
    return create_engine(
        url,
        isolation_level="READ COMMITTED",
        hide_parameters=True,
        pool_pre_ping=True,
        pool_timeout=5,
        connect_args={"connect_timeout": 3},
    )


def check_migration(engine: Engine) -> None:
    with engine.connect() as conn:
        revisions = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        if revisions != ["0011_inquiry_mandate"]:
            raise RuntimeError("Migrate the database to the expected revision before startup")
