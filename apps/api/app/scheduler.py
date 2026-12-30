"""APScheduler monthly job manager with hot rescheduling from /admin/settings."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import EnvSettings
from app.engine.runner import Runner
from app.schemas.api import SchedulerStatusDTO
from app.schemas.config import ScheduleConfig
from app.services.portal_store import PortalStore

logger = logging.getLogger(__name__)
MONTHLY_JOB_ID = "monthly_intelligence_job"


def previous_month_str(tz_name: str = "Asia/Shanghai", now: datetime | None = None) -> str:
    """Return the previous calendar month formatted as YYYY-MM in the configured timezone."""
    tz = ZoneInfo(tz_name)
    current = now.astimezone(tz) if now is not None else datetime.now(tz)
    if current.month == 1:
        return f"{current.year - 1:04d}-12"
    return f"{current.year:04d}-{current.month - 1:02d}"


class MonthlyScheduler:
    """Single-worker in-process APScheduler wrapper supporting hot reschedule."""

    def __init__(
        self,
        *,
        env: EnvSettings,
        portal_store: PortalStore,
        runner: Runner,
        bg_tasks: set[asyncio.Task],
    ) -> None:
        self._env = env
        self._store = portal_store
        self._runner = runner
        self._bg_tasks = bg_tasks
        self._scheduler = AsyncIOScheduler()
        self._config = ScheduleConfig()
        self._started = False

    def start(self, config: ScheduleConfig) -> None:
        self._config = config
        if not self._started:
            self._scheduler.start()
            self._started = True
        self.reschedule(config)

    def reschedule(self, config: ScheduleConfig) -> None:
        self._config = config
        if self._scheduler.get_job(MONTHLY_JOB_ID) is not None:
            self._scheduler.remove_job(MONTHLY_JOB_ID)

        if config.enabled and self._started:
            trigger = CronTrigger.from_crontab(config.cron, timezone=ZoneInfo(config.timezone))
            self._scheduler.add_job(
                self._run_scheduled_monthly,
                trigger=trigger,
                id=MONTHLY_JOB_ID,
                replace_existing=True,
                coalesce=True,
                max_instances=1,
            )

    def shutdown(self) -> None:
        if self._started:
            self._scheduler.shutdown(wait=False)
            self._started = False

    def status(self) -> SchedulerStatusDTO:
        job = self._scheduler.get_job(MONTHLY_JOB_ID) if self._started else None
        next_run = getattr(job, "next_run_time", None) if job is not None else None
        return SchedulerStatusDTO(
            running=bool(self._started and self._scheduler.running),
            enabled=self._config.enabled,
            cron=self._config.cron,
            timezone=self._config.timezone,
            next_run_time=next_run,
        )

    async def _run_scheduled_monthly(self) -> None:
        try:
            eff = await self._store.load_effective_config(self._env)
            if not eff.schedule.enabled:
                return
            month = previous_month_str(eff.schedule.timezone)
            run_detail, created = await self._store.create_monthly_run(
                month, eff.model_dump(mode="json")
            )
            if created:
                task = asyncio.create_task(self._runner.start(run_detail.id))
                self._bg_tasks.add(task)
                task.add_done_callback(self._bg_tasks.discard)
                logger.info("Scheduled monthly run started: %s (id=%s)", month, run_detail.id)
        except Exception:
            logger.exception("Scheduled monthly run failed to dispatch.")
