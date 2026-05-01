"""Phase 6 bot APScheduler wiring tests."""

from __future__ import annotations

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger


class _FakeBot:
    pass


def test_build_bot_scheduler_registers_instant_delivery_job():
    from bot.main import build_bot_scheduler

    scheduler = build_bot_scheduler(_FakeBot(), operator_notifier=None)
    job = scheduler.get_job("bot.instant_delivery")
    assert job is not None
    assert job.name == "instant_delivery"
    assert isinstance(job.trigger, IntervalTrigger)
    assert int(job.trigger.interval.total_seconds()) == 30
    assert job.max_instances == 1
    assert job.coalesce is True


def test_build_bot_scheduler_registers_digest_cron_job():
    from bot.main import build_bot_scheduler

    scheduler = build_bot_scheduler(_FakeBot(), operator_notifier=None)
    job = scheduler.get_job("bot.digest_delivery")
    assert job is not None
    assert job.name == "digest_delivery"
    assert isinstance(job.trigger, CronTrigger)
    assert "minute='*'" in str(job.trigger)
    assert job.max_instances == 1
    assert job.coalesce is True


def test_build_bot_scheduler_registers_health_summary_job():
    from bot.main import build_bot_scheduler

    scheduler = build_bot_scheduler(_FakeBot(), operator_notifier=None)
    job = scheduler.get_job("bot_job_health_summary")
    assert job is not None
    assert job.name == "job_health_summary"


async def test_main_starts_scheduler_and_shutdowns_before_session_close(monkeypatch):
    import bot.main as main_mod

    events: list[str] = []

    class _FakeSession:
        async def close(self) -> None:
            events.append("close")

    class _FakeBotWithSession:
        session = _FakeSession()

    class _FakeDispatcher:
        async def start_polling(self, bot) -> None:
            events.append("polling")

    class _FakeScheduler:
        def shutdown(self, wait: bool = True) -> None:
            events.append(f"shutdown:{wait}")

    async def _fake_build_dispatcher():
        return _FakeBotWithSession(), _FakeDispatcher()

    def _fake_start_bot_scheduler(bot, operator_notifier):
        events.append("start")
        return _FakeScheduler()

    monkeypatch.setattr(main_mod, "build_dispatcher", _fake_build_dispatcher)
    monkeypatch.setattr(main_mod, "start_bot_scheduler", _fake_start_bot_scheduler)

    await main_mod.main()

    assert events == ["start", "polling", "shutdown:False", "close"]
