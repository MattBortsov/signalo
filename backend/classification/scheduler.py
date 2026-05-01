"""Continuous classification loop — second asyncio.Task in FastAPI lifespan.

Mirrors backend/ingestion/scheduler.py. Phase 6 will replace this with
APScheduler — same function signatures, no rework needed.
"""
from __future__ import annotations

import asyncio
import random

import structlog
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI

from backend.classification.extraction import (
    GeminiExtractionError,
    build_genai_client,
)
from backend.classification.job import run_classification_cycle
from shared.config import get_settings
from shared.database import async_session_factory
from shared.scheduler import SchedulerMetrics, run_tracked_job

log = structlog.get_logger()


def add_classification_job(scheduler, metrics: SchedulerMetrics) -> bool:
    """Register the classification cycle as an APScheduler job."""
    settings = get_settings()
    if not settings.gemini_api_key:
        log.warning("classifier.disabled", reason="GEMINI_API_KEY missing")
        return False
    try:
        gemini_client = build_genai_client()
    except GeminiExtractionError as exc:
        log.warning("classifier.disabled", reason=str(exc))
        return False

    async def _run_classification_once() -> None:
        async with async_session_factory() as session:
            await run_classification_cycle(session, gemini_client=gemini_client)

    scheduler.add_job(
        run_tracked_job,
        trigger=IntervalTrigger(
            seconds=settings.classification_loop_interval_sec,
            jitter=settings.classification_loop_jitter_sec,
        ),
        id="backend.classification",
        name="classification",
        args=["classification", metrics, _run_classification_once],
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    return True


# Legacy compatibility wrapper; Phase 6 startup registers add_classification_job().
async def run_classification_loop() -> None:
    settings = get_settings()
    try:
        gemini_client = build_genai_client()
    except GeminiExtractionError as exc:
        log.warning("classifier.disabled", reason=str(exc))
        return

    log.info(
        "classifier.loop.start",
        interval_sec=settings.classification_loop_interval_sec,
        jitter_sec=settings.classification_loop_jitter_sec,
        batch_size=settings.classification_batch_size,
    )
    try:
        while True:
            try:
                async with async_session_factory() as session:
                    await run_classification_cycle(session, gemini_client=gemini_client)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.error("classifier.cycle_failed", exc_info=True)
            wait_sec = settings.classification_loop_interval_sec + random.randint(
                0, max(0, settings.classification_loop_jitter_sec)
            )
            await asyncio.sleep(wait_sec)
    except asyncio.CancelledError:
        log.info("classifier.loop.cancelled")
        raise


# Legacy compatibility wrapper; Phase 6 startup registers add_classification_job().
async def start_classification_task(app: FastAPI) -> asyncio.Task | None:
    settings = get_settings()
    if not settings.gemini_api_key:
        log.warning(
            "classifier.disabled",
            reason="GEMINI_API_KEY missing",
        )
        app.state.classification_task = None
        return None
    task = asyncio.create_task(run_classification_loop(), name="classifier_loop")
    app.state.classification_task = task
    return task
