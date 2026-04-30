"""BOT-01: bot command handlers."""

from bot.main import (
    CANCEL_IN_STATE_TEXT,
    CANCEL_OUT_OF_STATE_TEXT,
    DIGEST_PLACEHOLDER_TEXT,
    HELP_TEXT,
    STOP_TEXT,
)


def test_help_text_lists_all_commands():
    for cmd in ("/start", "/settings", "/pause", "/resume", "/stop", "/digest", "/help", "/cancel"):
        assert cmd in HELP_TEXT, f"{cmd} missing from HELP_TEXT"


def test_stop_text_mentions_resume():
    assert "/resume" in STOP_TEXT


def test_digest_placeholder_present():
    assert "Phase 5" in DIGEST_PLACEHOLDER_TEXT or "дайджест" in DIGEST_PLACEHOLDER_TEXT.lower()


def test_cancel_texts_distinct():
    assert CANCEL_IN_STATE_TEXT != CANCEL_OUT_OF_STATE_TEXT
