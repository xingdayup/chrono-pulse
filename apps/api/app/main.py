"""FastAPI application entrypoint with lifespan scheduler, Feishu notifier/clarifier & recovery."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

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
from app.engine.clarifier import ClarifierService
from app.engine.runner import Runner
from app.engine.store import PostgresRunRepository
from app.feishu.gateway_client import FeishuGatewayClient, HttpFeishuGatewayClient
from app.feishu.store import FeishuStore, PostgresFeishuStore
from app.llm.deepseek import DeepSeekClient
from app.retrieval.cninfo import CninfoClient
from app.retrieval.search_tavily import TavilySearcher
from app.routers import (
    admin_artifacts,
    admin_auth,
    admin_conflicts,
    admin_reports,
    admin_runs,
    admin_settings,
    internal_feishu,
    public,
)
from app.scheduler import MonthlyScheduler
from app.services.notifier import NotifierService
from app.services.portal_store import PortalStore, PostgresPortalStore
from app.storage.artifact_store import ArtifactStore
from app.wiki.service import WikiService
from app.wiki.store import PostgresWikiRepository

logger = logging.getLogger(__name__)


async def _recover_pending_wiki(wiki: WikiService, report_id: int) -> None:
    try:
        await wiki.sync_report(report_id)
    except Exception:
        logger.exception("Startup pending Wiki recovery failed for report %s", report_id)


def create_app(
    settings: EnvSettings | None = None,
    *,
    portal_store: PortalStore | None = None,
    runner: Runner | None = None,
    wiki_service: WikiService | None = None,
    feishu_store: FeishuStore | None = None,
    gateway_client: FeishuGatewayClient | None = None,
    clarifier: ClarifierService | None = None,
    enable_scheduler: bool = True,
) -> FastAPI:
    env = settings or get_env_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = env
        app.state.artifact_store = ArtifactStore(env.resolved_artifact_dir())
        app.state.login_limiter = LoginRateLimiter()
        app.state.bg_tasks = set()

        effective_gateway: FeishuGatewayClient = gateway_client or HttpFeishuGatewayClient(
            gateway_url=env.feishu_gateway_url,
            internal_token=env.internal_gateway_token.get_secret_value(),
        )
        engine = None

        if portal_store is None or runner is None:
            engine, session_factory = create_engine_and_sessionmaker(env)
            app.state.engine = engine
            app.state.session_factory = session_factory
            deepseek = DeepSeekClient(
                env.deepseek_api_key.get_secret_value(),
                base_url=env.deepseek_base_url,
            )
            tavily = TavilySearcher(env.tavily_api_key.get_secret_value())
            effective_wiki = wiki_service or WikiService(
                repo=PostgresWikiRepository(session_factory),
                llm=deepseek,
            )
            effective_portal = portal_store or PostgresPortalStore(session_factory)
            effective_feishu_store = feishu_store or PostgresFeishuStore(session_factory)
            effective_notifier = NotifierService(
                env=env, gateway=effective_gateway, feishu_store=effective_feishu_store
            )

            async def _on_ready(run_id: int, report_id: int) -> None:
                rep_dto = await effective_portal.get_admin_report(report_id)
                await effective_notifier.notify_run_ready(report=rep_dto, run_id=run_id)

            async def _on_failed(run_id: int) -> None:
                run_dto = await effective_portal.get_run_detail(run_id)
                await effective_notifier.notify_run_failed(run_dto)

            effective_runner = runner or Runner(
                repo=PostgresRunRepository(session_factory),
                searcher=tavily,
                llm=deepseek,
                disclosure_client=CninfoClient(),
                wiki_service=effective_wiki,
                artifact_store=app.state.artifact_store,
                on_run_ready=_on_ready,
                on_run_failed=_on_failed,
            )
            effective_clarifier = clarifier or ClarifierService(
                env=env,
                portal_store=effective_portal,
                feishu_store=effective_feishu_store,
                searcher=tavily,
                llm=deepseek,
                runner=effective_runner,
                notifier=effective_notifier,
                bg_tasks=app.state.bg_tasks,
            )
            app.state.wiki_service = effective_wiki
            app.state.portal_store = effective_portal
            app.state.runner = effective_runner
            app.state.feishu_store = effective_feishu_store
            app.state.notifier = effective_notifier
            app.state.clarifier = effective_clarifier
        else:
            app.state.portal_store = portal_store
            app.state.runner = runner
            app.state.wiki_service = wiki_service
            app.state.feishu_store = feishu_store
            app.state.notifier = (
                NotifierService(env=env, gateway=effective_gateway, feishu_store=feishu_store)
                if feishu_store is not None
                else None
            )
            app.state.clarifier = clarifier

        # Startup recovery: mark zombie RUNNING runs INTERRUPTED & resume pending Wiki syncs
        try:
            recovered_runs, pending_wiki_ids = (
                await app.state.portal_store.recover_interrupted_state()
            )
            if recovered_runs:
                logger.warning(
                    "Recovered %s interrupted RUNNING research runs on startup.", recovered_runs
                )
            if pending_wiki_ids and app.state.wiki_service is not None:
                for rid in pending_wiki_ids:
                    task = asyncio.create_task(_recover_pending_wiki(app.state.wiki_service, rid))
                    app.state.bg_tasks.add(task)
                    task.add_done_callback(app.state.bg_tasks.discard)
        except Exception:
            logger.exception("Startup recovery skipped due to database error.")

        # Monthly APScheduler (hot-reschedulable via PUT /api/admin/settings/schedule)
        scheduler: MonthlyScheduler | None = None
        if enable_scheduler:
            scheduler = MonthlyScheduler(
                env=env,
                portal_store=app.state.portal_store,
                runner=app.state.runner,
                bg_tasks=app.state.bg_tasks,
            )
            try:
                eff_cfg = await app.state.portal_store.load_effective_config(env)
                scheduler.start(eff_cfg.schedule)
            except Exception:
                logger.exception("Scheduler startup fell back to env defaults.")
                scheduler.start(env_fallback_schedule(env))
        app.state.scheduler = scheduler

        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown()
            for task in list(app.state.bg_tasks):
                task.cancel()
            if app.state.bg_tasks:
                await asyncio.gather(*app.state.bg_tasks, return_exceptions=True)
            if engine is not None:
                await engine.dispose()

    app = FastAPI(title="JiuMai API", version="0.3.0", lifespan=lifespan)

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

    @app.exception_handler(ValidationError)
    async def _pydantic_validation(_req: Request, exc: ValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": json.loads(exc.json())})

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "jiumai-api"}

    app.include_router(public.router)
    app.include_router(admin_auth.router)
    app.include_router(admin_runs.router)
    app.include_router(admin_reports.router)
    app.include_router(admin_settings.router)
    app.include_router(admin_artifacts.router)
    app.include_router(admin_conflicts.router)
    app.include_router(internal_feishu.router)

    return app


def env_fallback_schedule(env: EnvSettings):
    from app.schemas.config import ScheduleConfig

    return ScheduleConfig(
        enabled=env.monthly_schedule_enabled,
        cron=env.monthly_schedule_cron,
        timezone=env.monthly_schedule_timezone,
    )


app = create_app()
