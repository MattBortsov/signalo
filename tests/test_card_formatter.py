"""DEL-05: vacancy card formatter."""

from bot.delivery.formatter import EMPTY_CRITERIA_PLACEHOLDER, MAX_CARD_LEN, format_vacancy_card


def test_card_includes_source_link():
    card = format_vacancy_card("hello", "techjobs", 42, ["python"])
    assert "🔗 Источник: t.me/techjobs/42" in card


def test_card_includes_matched_criteria_line():
    card = format_vacancy_card("hello", "techjobs", 42, ["python", "remote"])
    assert "✅ Совпало: python, remote" in card


def test_card_handles_empty_criteria_list():
    card = format_vacancy_card("hello", "techjobs", 42, [])
    assert f"✅ Совпало: {EMPTY_CRITERIA_PLACEHOLDER}" in card


def test_card_handles_dict_criteria():
    card = format_vacancy_card("hello", "ch", 1, [{"name": "remote"}, {"name": "python"}])
    assert "remote" in card and "python" in card


def test_card_truncates_at_max_length():
    long_text = "x" * 5000
    card = format_vacancy_card(long_text, "ch", 1, ["a"])
    assert len(card) <= MAX_CARD_LEN
    assert card.endswith("✅ Совпало: a")


def test_card_starts_with_raw_text_when_short():
    card = format_vacancy_card("hello world", "ch", 1, ["a"])
    assert card.startswith("hello world")


def test_card_handles_none_text():
    card = format_vacancy_card(None, "ch", 1, ["a"])
    assert "🔗 Источник: t.me/ch/1" in card
