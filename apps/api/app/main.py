"""FastAPI application entrypoint for the minimal closed loop."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import EnvSettings, get_env_settings
from app.core.errors import (
    ConfigError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security import LoginRateLimiter
from app.db.session import create_engine_and_sessionmaker
from app.engine.runner import Runner
from app.engine.store import PostgresRunRepository
from app.llm.deepseek import DeepSeekClient
from app.retrieval.cninfo import CninfoClient
from app.retrieval.search_tavily import TavilySearcher
from app.routers import admin_auth, admin_reports, admin_runs, public
from app.services.portal_store import PortalStore, PostgresPortalStore
from app.storage.artifact_store import ArtifactStore
from app.wiki.service import WikiService
from app.wiki.store import PostgresWikiRepository


def create_app(
    settings: EnvSettings | None = None,
    *,
    portal_store: PortalStore | None = None,
    runner: Runner | None = None,
    wiki_service: WikiService | None = None,
) -> FastAPI:
    env = settings or get_env_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = env
        app.state.artifact_store = ArtifactStore(env.resolved_artifact_dir())
        app.state.login_limiter = LoginRateLimiter()
        app.state.bg_tasks = set()

        engine = None
        if portal_store is None or runner is None:
            engine, session_factory = create_engine_and_sessionmaker(env)
            app.state.engine = engine
            app.state.session_factory = session_factory
            deepseek = DeepSeekClient(
                env.deepseek_api_key.get_secret_value(),
                base_url=env.deepseek_base_url,
            )
            effective_wiki = wiki_service or WikiService(
                repo=PostgresWikiRepository(session_factory),
                llm=deepseek,
            )
            app.state.wiki_service = effective_wiki
            app.state.portal_store = portal_store or PostgresPortalStore(session_factory)
            app.state.runner = runner or Runner(
                repo=PostgresRunRepository(session_factory),
                searcher=TavilySearcher(env.tavily_api_key.get_secret_value()),
                llm=deepseek,
                disclosure_client=CninfoClient(),
                wiki_service=effective_wiki,
                artifact_store=app.state.artifact_store,
            )
        else:
            app.state.portal_store = portal_store
            app.state.runner = runner
            app.state.wiki_service = wiki_service

        try:
            yield
        finally:
            for task in list(app.state.bg_tasks):
                task.cancel()
            if app.state.bg_tasks:
                await asyncio.gather(*app.state.bg_tasks, return_exceptions=True)
            if engine is not None:
                await engine.dispose()

    app = FastAPI(title="JiuMai API", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(NotFoundError)
    async def _not_found(_req: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ConflictError)
    async def _conflict(_req: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(UnauthorizedError)
    async def _unauthorized(_req: Request, exc: UnauthorizedError) -> JSONResponse:
        return JSONResponse(status_code=401, content={"detail": str(exc)})

    @app.exception_handler(ForbiddenError)
    async def _forbidden(_req: Request, exc: ForbiddenError) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(ConfigError)
    async def _config_err(_req: Request, exc: ConfigError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "jiumai-api"}

    app.include_router(public.router)
    app.include_router(admin_auth.router)
    app.include_router(admin_runs.router)
    app.include_router(admin_reports.router)

    return app


app = create_app()
