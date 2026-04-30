"""BOT-02, BOT-03, BOT-04: settings wizard FSM."""
import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from bot.fsm.states import SettingsWizard
from bot.fsm.wizard import (
    DONE_CALLBACK,
    SENIORITY_CHOICES,
    TOGGLE_PREFIX,
    WIZARD_FIELDS,
    WORK_FORMAT_CHOICES,
    _build_toggle_keyboard,
    _format_list,
    _parse_csv,
)


def test_states_group_has_six_states():
    states = [s for s in SettingsWizard.__all_states__]
    assert len(states) == 6


def test_wizard_fields_match_states():
    state_names = [s.state.split(":")[-1] for s in SettingsWizard.__all_states__]
    assert set(state_names) == set(WIZARD_FIELDS)


def test_parse_csv_strips_and_drops_empty():
    assert _parse_csv("python, fastapi, , redis ") == ["python", "fastapi", "redis"]
    assert _parse_csv("") == []
    assert _parse_csv("   ") == []


def test_format_list_default_dash():
    assert _format_list([]) == "—"
    assert _format_list(["a", "b"]) == "a, b"


def test_toggle_keyboard_marks_selected():
    kb = _build_toggle_keyboard(WORK_FORMAT_CHOICES, ["remote"])
    flat = [b for row in kb.inline_keyboard for b in row]
    labels = [b.text for b in flat]
    assert "✓ remote" in labels
    assert "hybrid" in labels
    assert "office" in labels
    assert flat[-1].callback_data == DONE_CALLBACK


def test_toggle_callback_data_uses_prefix():
    kb = _build_toggle_keyboard(SENIORITY_CHOICES, [])
    rows_no_done = kb.inline_keyboard[:-1]
    for row in rows_no_done:
        for btn in row:
            assert btn.callback_data.startswith(TOGGLE_PREFIX)


@pytest.mark.asyncio
async def test_fsm_state_set_and_clear_via_memory_storage():
    storage = MemoryStorage()
    key = StorageKey(bot_id=1, chat_id=1, user_id=1)
    ctx = FSMContext(storage=storage, key=key)
    await ctx.set_state(SettingsWizard.work_formats)
    await ctx.update_data(work_formats=["remote"])
    assert (await ctx.get_state()) == SettingsWizard.work_formats.state
    await ctx.clear()
    assert (await ctx.get_state()) is None
    assert (await ctx.get_data()) == {}
    await storage.close()


@pytest.mark.asyncio
async def test_fsm_state_persists_across_storage_reuse():
    storage = MemoryStorage()
    key = StorageKey(bot_id=1, chat_id=1, user_id=42)
    ctx1 = FSMContext(storage=storage, key=key)
    await ctx1.set_state(SettingsWizard.skills)
    await ctx1.update_data(skills=["python"])
    ctx2 = FSMContext(storage=storage, key=key)
    assert (await ctx2.get_state()) == SettingsWizard.skills.state
    assert (await ctx2.get_data()) == {"skills": ["python"]}
    await storage.close()
