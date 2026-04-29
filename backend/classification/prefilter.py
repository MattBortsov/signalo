"""Rule-based prefilter (CLS-01).

Two-stage gate per CONTEXT decisions:
  Stage 0 (hard reject): no text or whitespace-only → NOT_VACANCY
  Stage 1 (keyword gate): lowercase substring match against JOB_KEYWORDS;
                          zero hits → NOT_VACANCY
  Stage 2 (regex confirmation): any keyword hit OR any JOB_REGEXES match
                                → AMBIGUOUS (caller sends to Gemini)

Pure function — no DB, no I/O, no network. Tested in milliseconds.
Per Phase 2 STATE.md note: target ≥75% rejection rate.
"""
from __future__ import annotations

import enum
import re

__all__ = ["PrefilterResult", "classify_text", "JOB_KEYWORDS", "JOB_REGEXES"]


class PrefilterResult(str, enum.Enum):
    NOT_VACANCY = "NOT_VACANCY"
    AMBIGUOUS = "AMBIGUOUS"


# Russian + English job-posting vocabulary. Lowercase, substring-matched.
JOB_KEYWORDS: tuple[str, ...] = (
    # English — role / hiring signals
    "hiring", "we're hiring", "we are hiring", "job opening", "job opportunity",
    "vacancy", "position", "open role", "open position", "join our team",
    "looking for", "seeking", "apply now", "send your cv", "send your resume",
    "send resume", "send cv", "remote", "hybrid", "on-site", "onsite", "full-time",
    "part-time", "contract", "freelance", "salary", "compensation",
    "engineer", "developer", "designer", "manager", "analyst", "architect",
    "junior", "middle", "senior", "lead", "principal", "intern",
    # Russian — role / hiring signals
    "вакансия", "вакансии", "ищем", "требуется", "нужен", "нужна", "нужны",
    "разработчик", "разработчика", "программист", "инженер", "дизайнер",
    "менеджер", "аналитик", "архитектор",
    "удалёнка", "удаленка", "удалённо", "удаленно", "офис", "гибрид",
    "зарплата", "зп", "оклад", "доход",
    "джун", "мидл", "сеньор", "тимлид", "стажёр", "стажер",
    "опыт работы", "резюме", "отклик", "откликнуться", "отправь резюме",
    "fulltime", "полный день", "частичная занятость",
)

# Stronger signals — explicit job-posting markers.
JOB_REGEXES: tuple[re.Pattern, ...] = (
    re.compile(r"\b(?:we['']?re|we are)\s+hiring\b", re.IGNORECASE),
    re.compile(r"#(?:hiring|job|vacancy|вакансия)\b", re.IGNORECASE),
    re.compile(r"\b\d+\s*[kк]\s*(?:usd|rub|\$|₽|руб)\b", re.IGNORECASE),  # 200k USD, 300к руб
    re.compile(r"(?:зарплата|зп|оклад|salary)\s*[:\-—]?\s*\d", re.IGNORECASE),
    re.compile(r"\b(?:senior|middle|junior|lead|principal|intern)\s+\w+", re.IGNORECASE),
    re.compile(r"(?:апплай|apply|откликнуться)\s*[:\-—]?", re.IGNORECASE),
)


def classify_text(text: str | None) -> PrefilterResult:
    """Return NOT_VACANCY or AMBIGUOUS for a raw message body.

    Decisions (per phase CONTEXT):
      - text is None / empty / whitespace-only → NOT_VACANCY (media-only)
      - any keyword hit (case-insensitive substring) → AMBIGUOUS
      - any regex hit → AMBIGUOUS
      - otherwise → NOT_VACANCY
    """
    if text is None:
        return PrefilterResult.NOT_VACANCY
    stripped = text.strip()
    if not stripped:
        return PrefilterResult.NOT_VACANCY
    lower = stripped.lower()
    for kw in JOB_KEYWORDS:
        if kw in lower:
            return PrefilterResult.AMBIGUOUS
    for pattern in JOB_REGEXES:
        if pattern.search(stripped):
            return PrefilterResult.AMBIGUOUS
    return PrefilterResult.NOT_VACANCY
