"""Guard the temporary cluster and only migrate databases we just created."""

import os
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url

ROOT = Path(__file__).resolve().parents[1]


def isolated_server():
    value = os.getenv("SPUR_TEST_DATABASE_URL")
    if not value:
        raise RuntimeError("SPUR_TEST_DATABASE_URL is required. No development fallback.")
    url = make_url(value)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
        or not url.port or url.port == 5432 or url.query
    ):
        raise RuntimeError("Tests require a dedicated local pg_virtualenv instance.")
    if dev := os.getenv("SPUR_DATABASE_URL"):
        other = make_url(dev)
        if (other.port or 5432) == url.port and other.database == url.database:
            raise RuntimeError("Development and test databases must be separate.")
    return create_engine(url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 3})


@contextmanager
def fresh_database():
    """Use our own random database, even on the ephemeral cluster."""
    admin = isolated_server()
    name = f"spur_test_{uuid4().hex}"
    try:
        with admin.connect() as conn:
            path = conn.exec_driver_sql("SHOW data_directory").scalar_one()
            version = int(conn.exec_driver_sql("SHOW server_version_num").scalar_one())
            if not path.startswith("/tmp/pg_virtualenv.") or version // 10000 != 16:
                raise RuntimeError("Tests require an isolated pg_virtualenv PostgreSQL 16 cluster.")
            conn.exec_driver_sql(f"CREATE DATABASE {name} TEMPLATE template0 ENCODING 'UTF8'")
            engine = create_engine(admin.url.set(database=name), hide_parameters=True)
            try:
                yield engine
            finally:
                engine.dispose()
                conn.exec_driver_sql(f"DROP DATABASE {name}")
    finally:
        admin.dispose()


def migrate(db, target="head", *, downgrade=False):
    cfg = Config(ROOT / "alembic.ini")
    with db.connect() as conn:
        cfg.attributes["connection"] = conn
        if target == "base" or downgrade:
            command.downgrade(cfg, target)
        else:
            command.upgrade(cfg, target)
