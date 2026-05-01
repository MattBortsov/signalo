"""Continuous polling loop for active source channels.

Started by the FastAPI lifespan as a single asyncio.Task. Pulls all active
sources whose flood_wait_until has elapsed, opens one Telethon connection,
and calls backend.ingestion.poller.poll_source on each in sequence (with a
small inter-source delay to avoid Telegram flood cascades — Pitfall 1).
"""
from __future__ import annotations

import asyncio
import random
from datetime import datetime, timezone

import structlog
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI
from sqlalchemy import select

from backend.ingestion.poller import poll_source
from backend.ingestion.telethon_client import build_telethon_client
from shared.config import get_settings
from shared.database import async_session_factory
from shared.models import Source
from shared.scheduler import SchedulerMetrics, run_tracked_job

log = structlog.get_logger()


INTER_SOURCE_DELAY_SEC = 2  # Pitfall 1: stagger channel polls


async def _list_pollable_source_ids() -> list[int]:
    """Return IDs of active sources whose flood_wait_until has elapsed."""
    now = datetime.now(timezone.utc)
    async with async_session_factory() as session:
        stmt = (
            select(Source.id)
            .where(Source.is_active.is_(True))
            .where((Source.flood_wait_until.is_(None)) | (Source.flood_wait_until <= now))
            .order_by(Source.id)
        )
        result = await session.execute(stmt)
        return [row[0] for row in result.all()]


async def _run_one_cycle() -> None:
    """One pass: list pollable sources, open a Telethon client, poll each one."""
    source_ids = await _list_pollable_source_ids()
    if not source_ids:
        log.info("poller.cycle_skip", reason="no_pollable_sources")
        return
    async with build_telethon_client() as client:
        for source_id in source_ids:
            async with async_session_factory() as session:
                source = await session.get(Source, source_id)
                if source is None or not source.is_active:
                    continue
                await poll_source(source, client, session)
            # Stagger inter-source polls (Pitfall 1)
            await asyncio.sleep(INTER_SOURCE_DELAY_SEC)


def add_polling_job(scheduler, metrics: SchedulerMetrics) -> bool:
    """Register the polling cycle as an APScheduler job."""
    settings = get_settings()
    if (
        not settings.telegram_session_string
        or settings.telegram_api_id == 0
        or not settings.telegram_api_hash
    ):
        log.warning(
            "poller.disabled",
            reason="telegram credentials missing",
            has_session=bool(settings.telegram_session_string),
            has_api_id=bool(settings.telegram_api_id),
            has_api_hash=bool(settings.telegram_api_hash),
        )
        return False
    scheduler.add_job(
        run_tracked_job,
        trigger=IntervalTrigger(
            seconds=settings.poller_interval_sec,
            jitter=settings.poller_jitter_sec,
        ),
        id="backend.poller",
        name="poller",
        args=["poller", metrics, _run_one_cycle],
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    return True


# Legacy compatibility wrapper; Phase 6 startup registers add_polling_job().
async def run_polling_loop() -> None:
    """Top-level polling loop. Runs until cancelled.

    On exception in a single cycle, logs and continues — the loop must not
    die on a transient error (e.g. Telethon disconnect, DB blip).
    """
    settings = get_settings()
    log.info(
        "poller.loop.start",
        interval_sec=settings.poller_interval_sec,
        jitter_sec=settings.poller_jitter_sec,
    )
    try:
        while True:
            try:
                await _run_one_cycle()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.error("poller.cycle_failed", exc_info=True)
            wait_sec = settings.poller_interval_sec + random.randint(
                0, max(0, settings.poller_jitter_sec)
            )
            await asyncio.sleep(wait_sec)
    except asyncio.CancelledError:
        log.info("poller.loop.cancelled")
        raise


# Legacy compatibility wrapper; Phase 6 startup registers add_polling_job().
async def start_polling_task(app: FastAPI) -> asyncio.Task | None:
    """Start the polling loop as a background asyncio.Task.

    Returns None (and logs a warning) if Telethon credentials are missing —
    so a developer can run FastAPI locally without setting up Telegram auth.
    """
    settings = get_settings()
    if (
        not settings.telegram_session_string
        or settings.telegram_api_id == 0
        or not settings.telegram_api_hash
    ):
        log.warning(
            "poller.disabled",
            reason="telegram credentials missing",
            has_session=bool(settings.telegram_session_string),
            has_api_id=bool(settings.telegram_api_id),
            has_api_hash=bool(settings.telegram_api_hash),
        )
        app.state.polling_task = None
        return None
    task = asyncio.create_task(run_polling_loop(), name="poller_loop")
    app.state.polling_task = task
    return task
