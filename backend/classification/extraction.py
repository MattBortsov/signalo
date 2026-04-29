"""Gemini structured extraction (CLS-02, CLS-03, CLS-04).

Uses google-genai 1.73.1 (NOT the deprecated google-generativeai).
Returns a strict Pydantic VacancyExtraction object. On any error
(timeout, safety filter, quota, validation, network) raises
GeminiExtractionError so the caller can leave raw_message pending
for next-cycle retry — never returns a half-baked object.
"""
from __future__ import annotations

import asyncio
from typing import Optional

import structlog
from pydantic import BaseModel, Field, ValidationError

from shared.config import get_settings

__all__ = [
    "VacancyExtraction",
    "extract_vacancy",
    "GeminiExtractionError",
    "build_genai_client",
    "SYSTEM_INSTRUCTION",
]

log = structlog.get_logger()


class GeminiExtractionError(Exception):
    """Raised on any Gemini-side failure: timeout, safety, quota, validation, network."""


class VacancyExtraction(BaseModel):
    """Strict response schema for Gemini structured extraction (CLS-03)."""

    title: Optional[str] = None
    company: Optional[str] = None
    seniority: Optional[str] = None  # junior / middle / senior / lead / principal / intern
    work_format: Optional[str] = None  # remote / hybrid / office
    location: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    currency: Optional[str] = None  # ISO-ish: USD / RUB / EUR
    skills: list[str] = Field(default_factory=list)
    contact: Optional[str] = None
    apply_url: Optional[str] = None
    confidence_score: float = Field(..., ge=0.0, le=1.0)


SYSTEM_INSTRUCTION = (
    "You are a structured data extractor for job postings from Telegram channels. "
    "Given the message text, return a JSON object matching the VacancyExtraction schema. "
    "Rules:\n"
    "- title: short job title (e.g., 'Senior Python Developer'). Null if unclear.\n"
    "- company: organization name. Null if not stated.\n"
    "- seniority: one of junior / middle / senior / lead / principal / intern. Null if unclear.\n"
    "- work_format: one of remote / hybrid / office. Null if not stated.\n"
    "- location: city or region. Null if remote-only or not stated.\n"
    "- salary_min / salary_max: integer values in the stated currency. Null if not stated.\n"
    "- currency: ISO 4217 code (USD, RUB, EUR). Null if salary not stated.\n"
    "- skills: list of skill strings as written (e.g., ['Python', 'PostgreSQL']). Empty list if none stated.\n"
    "- contact: telegram handle, email, or contact name. Null if absent.\n"
    "- apply_url: a single URL to apply. Null if absent.\n"
    "- confidence_score: 0.0–1.0 reflecting your certainty that this is a real job posting AND that the extraction is faithful. "
    "Use 0.9+ only when the message is unambiguously a job ad with most fields clearly present. "
    "Use <0.5 when the message might not be a job posting at all, or extraction had to guess."
)


def build_genai_client():
    """Construct a google-genai Client from settings. Raises if API key missing."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise GeminiExtractionError("missing GEMINI_API_KEY")
    # Local import keeps module importable in environments without google-genai installed
    # (tests can patch build_genai_client to avoid the real SDK).
    from google import genai  # noqa: PLC0415

    return genai.Client(api_key=settings.gemini_api_key)


async def extract_vacancy(text: str, client=None) -> VacancyExtraction:
    """Call Gemini structured-output and return a typed VacancyExtraction.

    Raises GeminiExtractionError on any failure path so the caller can
    mark the raw_message as pending for retry next cycle (CONTEXT decision).
    """
    settings = get_settings()
    from google.genai import types as genai_types  # noqa: PLC0415

    if client is None:
        client = build_genai_client()

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=VacancyExtraction,
        system_instruction=SYSTEM_INSTRUCTION,
    )

    try:
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=settings.gemini_model,
                contents=text,
                config=config,
            ),
            timeout=settings.gemini_request_timeout_sec,
        )
    except asyncio.TimeoutError as exc:
        raise GeminiExtractionError(
            f"gemini timeout after {settings.gemini_request_timeout_sec}s"
        ) from exc
    except Exception as exc:  # network, quota, safety filter
        raise GeminiExtractionError(f"gemini call failed: {exc}") from exc

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, VacancyExtraction):
        return parsed
    # Fallback: parse response.text manually if SDK didn't populate `parsed`.
    raw = getattr(response, "text", None)
    if not raw:
        raise GeminiExtractionError("gemini response had no parsed object and no text")
    try:
        return VacancyExtraction.model_validate_json(raw)
    except ValidationError as exc:
        raise GeminiExtractionError(f"gemini response failed schema validation: {exc}") from exc
