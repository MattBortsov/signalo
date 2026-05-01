from datetime import datetime

import pytest

from bot.delivery.digest import _is_digest_due, parse_digest_schedule


def test_parse_digest_schedule_accepts_1_to_4_slots():
    assert parse_digest_schedule("09:00") == {"09:00"}
    assert parse_digest_schedule("09:00,13:00,18:00,22:00") == {"09:00", "13:00", "18:00", "22:00"}


def test_parse_digest_schedule_rejects_more_than_4_slots():
    with pytest.raises(ValueError):
        parse_digest_schedule("06:00,09:00,12:00,15:00,18:00")


def test_is_digest_due_matches_current_slot():
    now = datetime.strptime("2026-04-30 13:00", "%Y-%m-%d %H:%M")
    assert _is_digest_due(now, "09:00,13:00") is True
    assert _is_digest_due(now, "09:00,18:00") is False
