"""Phase 6 backend APScheduler wiring tests."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI

from shared.config import get_settings
from shared.scheduler import (
    ALERT_THROTTLE_SEC,
    HEALTH_SUMMARY_INTERVAL_SEC,
    SchedulerMetrics,
    add_health_summary_job,
    attach_job_error_listener,
    run_tracked_job,
)


async def _noop() -> None:
    return None


async def test_run_tracked_job_records_success_metrics():
    metrics = SchedulerMetrics()
    result = await run_tracked_job("classification", metrics, _noop)
    assert result is None
    assert "classification" in metrics.last_run_at
    assert "classification" in metrics.last_duration_ms
    assert metrics.last_duration_ms["classification"] >= 0


async def test_run_tracked_job_records_failure_metrics():
    metrics = SchedulerMetrics()

    async def _boom() -> None:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        await run_tracked_job("matching", metrics, _boom)
    assert metrics.error_count_since_start["matching"] == 1
    assert "matching" in metrics.last_run_at
    assert "matching" in metrics.last_duration_ms


async def test_error_listener_throttles_operator_alerts():
    scheduler = AsyncIOScheduler(timezone="UTC")
    metrics = SchedulerMetrics()
    calls: list[str] = []

    async def _notify(message: str) -> None:
        calls.append(message)

    attach_job_error_listener(
        scheduler,
        metrics=metrics,
        operator_notifier=_notify,
        is_production=True,
        service_name="backend",
    )
    scheduler.add_job(_noop, id="backend.test", name="test_job")
    callback, _mask = scheduler._listeners[0]
    event = SimpleNamespace(job_id="backend.test", exception=RuntimeError("boom"))

    callback(event)
    await asyncio.sleep(0)
    callback(event)
    await asyncio.sleep(0)

    assert len(calls) == 1
    assert "backend scheduler job failed: test_job" in calls[0]
    assert metrics._last_alerted["test_job"] > 0
    assert ALERT_THROTTLE_SEC == 3600


def test_add_health_summary_job_registers_interval_job():
    scheduler = AsyncIOScheduler(timezone="UTC")
    metrics = SchedulerMetrics()
    add_health_summary_job(scheduler, metrics=metrics, service_name="backend")
    job = scheduler.get_job("backend_job_health_summary")
    assert job is not None
    assert job.name == "job_health_summary"
    assert isinstance(job.trigger, IntervalTrigger)
    assert int(job.trigger.interval.total_seconds()) == HEALTH_SUMMARY_INTERVAL_SEC


def test_add_polling_job_registers_when_credentials_exist(monkeypatch):
    from backend.ingestion.scheduler import add_polling_job

    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "session")
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash")
    get_settings.cache_clear()

    scheduler = AsyncIOScheduler(timezone="UTC")
    assert add_polling_job(scheduler, SchedulerMetrics()) is True
    job = scheduler.get_job("backend.poller")
    assert job is not None
    assert job.name == "poller"
    assert isinstance(job.trigger, IntervalTrigger)
    assert int(job.trigger.interval.total_seconds()) == 300
    assert job.trigger.jitter == 30
    assert job.max_instances == 1
    assert job.coalesce is True


def test_add_polling_job_skips_when_credentials_missing(monkeypatch):
    from backend.ingestion.scheduler import add_polling_job

    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "")
    monkeypatch.setenv("TELEGRAM_API_ID", "0")
    monkeypatch.setenv("TELEGRAM_API_HASH", "")
    get_settings.cache_clear()

    scheduler = AsyncIOScheduler(timezone="UTC")
    assert add_polling_job(scheduler, SchedulerMetrics()) is False
    assert scheduler.get_job("backend.poller") is None


def test_add_classification_job_registers_with_gemini_key(monkeypatch):
    from backend.classification import scheduler as classification_scheduler

    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    get_settings.cache_clear()
    monkeypatch.setattr(classification_scheduler, "build_genai_client", lambda: object())

    scheduler = AsyncIOScheduler(timezone="UTC")
    assert classification_scheduler.add_classification_job(scheduler, SchedulerMetrics()) is True
    job = scheduler.get_job("backend.classification")
    assert job is not None
    assert job.name == "classification"
    assert isinstance(job.trigger, IntervalTrigger)
    assert int(job.trigger.interval.total_seconds()) == 120
    assert job.trigger.jitter == 15
    assert job.max_instances == 1
    assert job.coalesce is True


def test_add_classification_job_skips_without_gemini_key(monkeypatch):
    from backend.classification.scheduler import add_classification_job

    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    scheduler = AsyncIOScheduler(timezone="UTC")
    assert add_classification_job(scheduler, SchedulerMetrics()) is False
    assert scheduler.get_job("backend.classification") is None


def test_add_matching_job_registers(monkeypatch):
    from backend.matching.scheduler import add_matching_job

    get_settings.cache_clear()
    scheduler = AsyncIOScheduler(timezone="UTC")
    assert add_matching_job(scheduler, SchedulerMetrics()) is True
    job = scheduler.get_job("backend.matching")
    assert job is not None
    assert job.name == "matching"
    assert isinstance(job.trigger, IntervalTrigger)
    assert int(job.trigger.interval.total_seconds()) == 300
    assert job.trigger.jitter == 15
    assert job.max_instances == 1
    assert job.coalesce is True


async def test_start_backend_scheduler_starts_and_stores_state(monkeypatch):
    from backend import scheduler as backend_scheduler

    started = False

    class _FakeScheduler:
        def __init__(self, timezone: str):
            self.timezone = timezone
            self.jobs = ["poller", "classification", "matching", "health"]

        def start(self) -> None:
            nonlocal started
            started = True

        def get_jobs(self):
            return self.jobs

    monkeypatch.setattr(backend_scheduler, "AsyncIOScheduler", _FakeScheduler)
    monkeypatch.setattr(backend_scheduler, "attach_job_error_listener", lambda *a, **k: None)
    monkeypatch.setattr(backend_scheduler, "add_polling_job", lambda *a, **k: True)
    monkeypatch.setattr(backend_scheduler, "add_classification_job", lambda *a, **k: True)
    monkeypatch.setattr(backend_scheduler, "add_matching_job", lambda *a, **k: True)
    monkeypatch.setattr(backend_scheduler, "add_health_summary_job", lambda *a, **k: None)

    app = FastAPI()
    scheduler = await backend_scheduler.start_backend_scheduler(app, operator_notifier=_noop)
    assert started is True
    assert app.state.backend_scheduler is scheduler
    assert isinstance(app.state.backend_scheduler_metrics, SchedulerMetrics)


async def test_lifespan_starts_scheduler_and_shutdowns(monkeypatch):
    import backend.main as main_mod

    events: list[str] = []

    class _FakeScheduler:
        def shutdown(self, wait: bool = True) -> None:
            events.append(f"shutdown:{wait}")

    async def _fake_to_thread(*_args, **_kwargs):
        events.append("upgrade")

    async def _fake_start_backend_scheduler(app, operator_notifier):
        events.append("start")
        return _FakeScheduler()

    monkeypatch.setattr(main_mod.asyncio, "to_thread", _fake_to_thread)
    monkeypatch.setattr(
        "backend.scheduler.start_backend_scheduler",
        _fake_start_backend_scheduler,
    )

    app = FastAPI()
    async with main_mod.lifespan(app):
        events.append("yielded")

    assert events == ["upgrade", "start", "yielded", "shutdown:False"]
