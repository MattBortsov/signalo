"""Continuous matching loop task."""
from __future__ import annotations

import asyncio
import random

import structlog
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI

from backend.matching.job import run_matching_cycle
from shared.database import async_session_factory
from shared.config import get_settings
from shared.scheduler import SchedulerMetrics, run_tracked_job

log = structlog.get_logger()


def add_matching_job(scheduler, metrics: SchedulerMetrics) -> bool:
    """Register the matching cycle as an APScheduler job."""
    settings = get_settings()

    async def _run_matching_once() -> None:
        async with async_session_factory() as session:
            await run_matching_cycle(session)

    scheduler.add_job(
        run_tracked_job,
        trigger=IntervalTrigger(
            seconds=settings.matching_loop_interval_sec,
            jitter=settings.matching_loop_jitter_sec,
        ),
        id="backend.matching",
        name="matching",
        args=["matching", metrics, _run_matching_once],
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    return True


# Legacy compatibility wrapper; Phase 6 startup registers add_matching_job().
async def run_matching_loop() -> None:
    settings = get_settings()
    log.info(
        "matching.loop.start",
        interval_sec=settings.matching_loop_interval_sec,
        jitter_sec=settings.matching_loop_jitter_sec,
        batch_size=settings.matching_batch_size,
    )
    try:
        while True:
            try:
                async with async_session_factory() as session:
                    await run_matching_cycle(session)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.error("matching.cycle_failed", exc_info=True)
            wait_sec = settings.matching_loop_interval_sec + random.randint(
                0, max(0, settings.matching_loop_jitter_sec)
            )
            await asyncio.sleep(wait_sec)
    except asyncio.CancelledError:
        log.info("matching.loop.cancelled")
        raise


# Legacy compatibility wrapper; Phase 6 startup registers add_matching_job().
async def start_matching_task(app: FastAPI) -> asyncio.Task:
    task = asyncio.create_task(run_matching_loop(), name="matching_loop")
    app.state.matching_task = task
    return task
