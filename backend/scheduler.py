"""Backend APScheduler composition."""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI

from backend.classification.scheduler import add_classification_job
from backend.ingestion.scheduler import add_polling_job
from backend.matching.scheduler import add_matching_job
from shared.config import get_settings
from shared.scheduler import (
    SchedulerMetrics,
    add_health_summary_job,
    attach_job_error_listener,
)

log = structlog.get_logger()


async def start_backend_scheduler(app: FastAPI, operator_notifier) -> AsyncIOScheduler:
    settings = get_settings()
    metrics = SchedulerMetrics()
    scheduler = AsyncIOScheduler(timezone="UTC")
    attach_job_error_listener(
        scheduler,
        metrics=metrics,
        operator_notifier=operator_notifier,
        is_production=settings.is_production,
        service_name="backend",
    )
    add_polling_job(scheduler, metrics)
    add_classification_job(scheduler, metrics)
    add_matching_job(scheduler, metrics)
    add_health_summary_job(scheduler, metrics=metrics, service_name="backend")
    scheduler.start()
    app.state.backend_scheduler = scheduler
    app.state.backend_scheduler_metrics = metrics
    log.info("backend.scheduler.start", job_count=len(scheduler.get_jobs()))
    return scheduler
