"""Vacancy card formatter (DEL-05)."""

from __future__ import annotations

MAX_CARD_LEN = 4096
FOOTER_TEMPLATE = "\n\n🔗 Источник: t.me/{username}/{msg_id}\n✅ Совпало: {criteria}"
EMPTY_CRITERIA_PLACEHOLDER = "—"
TRUNCATION_MARKER = "…"


def _coerce_criterion(item) -> str:
    if isinstance(item, dict):
        return str(item.get("name", item))
    return str(item)


def format_vacancy_card(
    raw_text: str | None,
    source_username: str,
    telegram_message_id: int,
    matched_criteria: list,
) -> str:
    raw_text = raw_text or ""
    if matched_criteria:
        criteria_str = ", ".join(_coerce_criterion(c) for c in matched_criteria)
    else:
        criteria_str = EMPTY_CRITERIA_PLACEHOLDER
    footer = FOOTER_TEMPLATE.format(
        username=source_username,
        msg_id=telegram_message_id,
        criteria=criteria_str,
    )
    max_body_len = MAX_CARD_LEN - len(footer)
    if max_body_len <= 0:
        return footer[:MAX_CARD_LEN]
    if len(raw_text) > max_body_len:
        body = raw_text[: max_body_len - len(TRUNCATION_MARKER)] + TRUNCATION_MARKER
    else:
        body = raw_text
    return body + footer
