"""Unit tests for backend.classification.extraction."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.classification.extraction import (
    GeminiExtractionError,
    SYSTEM_INSTRUCTION,
    VacancyExtraction,
    build_genai_client,
    extract_vacancy,
)


def test_vacancy_extraction_schema_fields():
    m = VacancyExtraction(confidence_score=0.5)
    assert m.title is None
    assert m.skills == []
    assert m.confidence_score == 0.5


def test_vacancy_extraction_confidence_bounds():
    with pytest.raises(Exception):
        VacancyExtraction(confidence_score=1.5)
    with pytest.raises(Exception):
        VacancyExtraction(confidence_score=-0.1)


def test_system_instruction_present():
    assert "VacancyExtraction" in SYSTEM_INSTRUCTION
    assert "confidence_score" in SYSTEM_INSTRUCTION


def test_build_genai_client_missing_key(monkeypatch):
    from shared.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(GeminiExtractionError, match="missing GEMINI_API_KEY"):
        build_genai_client()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_extract_vacancy_returns_parsed():
    fake_extraction = VacancyExtraction(
        title="Senior Python Dev",
        company="Acme",
        confidence_score=0.85,
        skills=["Python", "PostgreSQL"],
    )
    response = MagicMock()
    response.parsed = fake_extraction

    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(return_value=response)

    result = await extract_vacancy("We are hiring a senior python dev at Acme", client=client)
    assert result.title == "Senior Python Dev"
    assert result.company == "Acme"
    assert result.confidence_score == 0.85


@pytest.mark.asyncio
async def test_extract_vacancy_falls_back_to_text():
    response = MagicMock()
    response.parsed = None
    response.text = '{"confidence_score": 0.7, "title": "Dev"}'
    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(return_value=response)

    result = await extract_vacancy("text", client=client)
    assert result.title == "Dev"
    assert result.confidence_score == 0.7


@pytest.mark.asyncio
async def test_extract_vacancy_wraps_network_error():
    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(side_effect=RuntimeError("boom"))
    with pytest.raises(GeminiExtractionError, match="gemini call failed"):
        await extract_vacancy("text", client=client)


@pytest.mark.asyncio
async def test_extract_vacancy_wraps_timeout():
    async def slow(*args, **kwargs):
        await asyncio.sleep(60)
    client = MagicMock()
    client.aio.models.generate_content = slow
    with patch("backend.classification.extraction.get_settings") as gs:
        gs.return_value.gemini_request_timeout_sec = 0
        gs.return_value.gemini_model = "gemini-2.5-flash-lite"
        with pytest.raises(GeminiExtractionError, match="gemini timeout"):
            await extract_vacancy("text", client=client)


@pytest.mark.asyncio
async def test_extract_vacancy_invalid_response_text():
    response = MagicMock()
    response.parsed = None
    response.text = '{"not_valid": true}'  # missing required confidence_score
    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(return_value=response)
    with pytest.raises(GeminiExtractionError, match="schema validation"):
        await extract_vacancy("text", client=client)
