"""Pydantic response models for /api/vacancies."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class VacancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    raw_message_id: int | None
    source_id: int | None
    fingerprint: str
    status: str  # serialized enum value
    title: str | None
    company: str | None
    seniority: str | None
    work_format: str | None
    location: str | None
    salary_min: int | None
    salary_max: int | None
    currency: str | None
    skills: list[str] | None
    contact: str | None
    apply_url: str | None
    confidence_score: float | None
    opportunity_category: str
    raw_text: str
    extracted_at: datetime
    created_at: datetime
    updated_at: datetime
