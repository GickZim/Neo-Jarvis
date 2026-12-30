from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from sqlalchemy import Engine

from app.ai.provider import AIProvider, OpenAICompatibleProvider
from app.api.v1.ai import router as ai_router
from app.api.v1.auth import router as auth_router
from app.api.v1.health import router as health_router
from app.api.v1.prospects import router as prospects_router
from app.api.v1.workspaces import router as workspaces_router
from app.config import Settings
from app.database import create_database_engine, create_session_factory
from app.errors import register_error_handling
from app.search.tavily import SearchProvider, TavilySearch


def create_app(
    settings: Settings | None = None,
    *,
    engine_factory: Callable[[Settings], Engine] = create_database_engine,
    ai_provider: AIProvider | None = None,
    search_provider: SearchProvider | None = None,
) -> FastAPI:
    app_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> Any:
        app.state.engine = engine_factory(app_settings)
        app.state.session_factory = create_session_factory(app.state.engine)
        provider = ai_provider
        key = app_settings.ai_api_key.get_secret_value()
        if provider is None and key:
            provider = OpenAICompatibleProvider(
                name=app_settings.ai_provider,
                base_url=app_settings.ai_base_url,
                api_key=key,
                model=app_settings.ai_model,
            )
        app.state.ai_provider = provider
        search = search_provider
        search_key = app_settings.tavily_api_key.get_secret_value()
        if search is None and search_key:
            search = TavilySearch(search_key)
        app.state.search_provider = search
        yield
        if isinstance(provider, OpenAICompatibleProvider):
            provider.close()
        if isinstance(search, TavilySearch):
            search.close()
        app.state.engine.dispose()

    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    app.state.settings = app_settings
    register_error_handling(app, app_settings.allowed_origins)
    for router in (health_router, auth_router, workspaces_router, ai_router, prospects_router):
        app.include_router(router, prefix="/api/v1")
    return app


app = create_app()
