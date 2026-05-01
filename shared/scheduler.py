"""Shared APScheduler helpers for Signalo background jobs."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import structlog
from apscheduler.events import EVENT_JOB_ERROR
from apscheduler.triggers.interval import IntervalTrigger

log = structlog.get_logger()

ALERT_THROTTLE_SEC = 3600
HEALTH_SUMMARY_INTERVAL_SEC = 600


@dataclass
class SchedulerMetrics:
    last_run_at: dict[str, str] = field(default_factory=dict)
    last_duration_ms: dict[str, int] = field(default_factory=dict)
    error_count_since_start: dict[str, int] = field(default_factory=dict)
    _last_alerted: dict[str, float] = field(default_factory=dict)


async def run_tracked_job(
    job_name: str,
    metrics: SchedulerMetrics,
    job_func: Callable[..., Awaitable[Any]],
    *args: Any,
    **kwargs: Any,
) -> Any:
    started = time.monotonic()
    metrics.last_run_at[job_name] = datetime.now(timezone.utc).isoformat()
    try:
        return await job_func(*args, **kwargs)
    except Exception:
        metrics.error_count_since_start[job_name] = (
            metrics.error_count_since_start.get(job_name, 0) + 1
        )
        raise
    finally:
        duration_ms = int((time.monotonic() - started) * 1000)
        metrics.last_duration_ms[job_name] = duration_ms


def attach_job_error_listener(
    scheduler,
    *,
    metrics: SchedulerMetrics,
    operator_notifier: Callable[[str], Awaitable[None]] | None,
    is_production: bool,
    service_name: str,
) -> None:
    def _on_job_error(event) -> None:
        job = scheduler.get_job(event.job_id)
        job_name = job.name if job is not None else event.job_id
        error = str(event.exception)
        log.error(
            "scheduler.job_error",
            service_name=service_name,
            job_name=job_name,
            error=error,
            exc_info=True,
        )
        if not (is_production and operator_notifier):
            return
        now = time.monotonic()
        last_alerted = metrics._last_alerted.get(job_name, 0.0)
        if now - last_alerted < ALERT_THROTTLE_SEC:
            return
        metrics._last_alerted[job_name] = now
        message = f"{service_name} scheduler job failed: {job_name}\n{error}"
        asyncio.create_task(operator_notifier(message))

    scheduler.add_listener(_on_job_error, EVENT_JOB_ERROR)


def add_health_summary_job(
    scheduler,
    *,
    metrics: SchedulerMetrics,
    service_name: str,
) -> None:
    async def _log_health_summary() -> None:
        job_names = sorted(
            set(metrics.last_run_at)
            | set(metrics.last_duration_ms)
            | set(metrics.error_count_since_start)
        )
        jobs = [
            {
                "job_name": job_name,
                "last_run_at": metrics.last_run_at.get(job_name),
                "last_duration_ms": metrics.last_duration_ms.get(job_name),
                "error_count_since_start": metrics.error_count_since_start.get(job_name, 0),
            }
            for job_name in job_names
        ]
        log.info("scheduler.health_summary", service_name=service_name, jobs=jobs)

    scheduler.add_job(
        _log_health_summary,
        trigger=IntervalTrigger(seconds=HEALTH_SUMMARY_INTERVAL_SEC),
        id=f"{service_name}_job_health_summary",
        name="job_health_summary",
        replace_existing=True,
    )
