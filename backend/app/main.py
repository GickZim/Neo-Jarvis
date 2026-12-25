from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from sqlalchemy import Engine

from app.api.v1.auth import router as auth_router
from app.api.v1.health import router as health_router
from app.api.v1.workspaces import router as workspaces_router
from app.config import Settings
from app.database import create_database_engine, create_session_factory
from app.errors import register_error_handling


def create_app(
    settings: Settings | None = None,
    *,
    engine_factory: Callable[[Settings], Engine] = create_database_engine,
) -> FastAPI:
    app_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> Any:
        app.state.engine = engine_factory(app_settings)
        app.state.session_factory = create_session_factory(app.state.engine)
        yield
        app.state.engine.dispose()

    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    app.state.settings = app_settings
    register_error_handling(app, app_settings.allowed_origins)
    for router in (health_router, auth_router, workspaces_router):
        app.include_router(router, prefix="/api/v1")
    return app


app = create_app()
