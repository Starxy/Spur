"""Local Spur application. Startup checks migrations without changing data."""

from asyncio import BoundedSemaphore
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from spur.api import handle_failure, router
from spur.errors import Failure
from spur.persistence import check_migration, database_url, make_engine
from spur.projects.development import Identity, LocalIdentities


async def storage_failure(request, exc):
    return await handle_failure(request, Failure("unavailable", reason="database"))


def create_app(url: str | None = None, identities: dict[str, Identity] | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.identities = LocalIdentities(identities)
        app.state.write_slots = BoundedSemaphore(8)
        engine = make_engine(url or database_url())
        try:
            check_migration(engine)
            app.state.engine = engine
            app.state.sessions = sessionmaker(engine)
            yield
        finally:
            engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)
    app.add_exception_handler(Failure, handle_failure)
    app.add_exception_handler(SQLAlchemyError, storage_failure)
    return app


app = create_app()
