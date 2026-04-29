"""Unit tests for backend.classification.prefilter (CLS-01)."""
from __future__ import annotations

import pytest

from backend.classification.prefilter import (
    PrefilterResult,
    classify_text,
)


def test_none_text():
    assert classify_text(None) == PrefilterResult.NOT_VACANCY


def test_empty_text():
    assert classify_text("") == PrefilterResult.NOT_VACANCY


def test_whitespace_only():
    assert classify_text("   \n  \t ") == PrefilterResult.NOT_VACANCY


def test_meme_no_keywords():
    assert classify_text("just a funny cat picture") == PrefilterResult.NOT_VACANCY


def test_english_hiring():
    assert classify_text("We're hiring a senior python developer, remote") == PrefilterResult.AMBIGUOUS


def test_russian_vacancy():
    assert classify_text("Вакансия: backend разработчик, зарплата 200к") == PrefilterResult.AMBIGUOUS


def test_keyword_case_insensitive():
    assert classify_text("HIRING NOW") == PrefilterResult.AMBIGUOUS


def test_salary_regex_only():
    # No bare keyword like "hiring"/"vacancy"; only the salary regex should fire.
    # ("senior" is also a JOB_KEYWORD so we avoid it; "engineer" is also; pick neutral wording.)
    assert classify_text("Pay: 250k USD for the right candidate") == PrefilterResult.AMBIGUOUS


def test_hashtag_regex():
    assert classify_text("Some news #hiring #remote") == PrefilterResult.AMBIGUOUS


NEGATIVES = [
    "Доброе утро! Сегодня обсудим новости рынка.",
    "Funny cat video — must watch",
    "Today's weather forecast: sunny with light rain",
    "Анонс конференции по астрономии на следующей неделе",
    "Recipe of the day: pasta carbonara",
    "Купил новый телефон, делюсь впечатлениями",
    "Breaking news: stock market closed higher today",
    "Подборка мемов про понедельник",
    "Photo dump from the weekend trip",
    "Курс валют на сегодня: доллар, евро",
    "Прочитал интересную книгу, рекомендую",
    "Daily reminder to drink water",
]

POSITIVES = [
    "We're hiring! Senior backend engineer, remote, 150k USD",
    "Ищем python разработчика на удалёнку, зп 250к руб",
    "Open position: Lead Designer (hybrid, Berlin)",
    "Вакансия: middle frontend, оклад 200000 руб, офис",
    "#hiring #python #remote — apply via DM",
    "Требуется DevOps инженер, опыт работы 3+ года, резюме на @hr",
    "Junior QA wanted — full-time, send your CV to careers@example.com",
    "Стажёр аналитик в команду, частичная занятость",
]


def test_rejection_rate_corpus():
    neg_correct = sum(1 for n in NEGATIVES if classify_text(n) == PrefilterResult.NOT_VACANCY)
    pos_correct = sum(1 for p in POSITIVES if classify_text(p) == PrefilterResult.AMBIGUOUS)
    assert neg_correct >= 11, f"only {neg_correct}/12 negatives rejected: {[(n, classify_text(n)) for n in NEGATIVES]}"
    assert pos_correct == 8, f"only {pos_correct}/8 positives flagged: {[(p, classify_text(p)) for p in POSITIVES]}"
