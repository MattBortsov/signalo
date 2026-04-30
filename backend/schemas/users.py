from __future__ import annotations
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class UserCreate(BaseModel):
    telegram_user_id: int = Field(..., gt=0)
    username: str | None = None
    language: str = "en"
    timezone: str = "UTC"
    delivery_mode: str = "instant"  # instant|digest


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    telegram_user_id: int
    username: str | None
    language: str
    timezone: str
    notifications_enabled: bool
    delivery_mode: str
    created_at: datetime


class SubscriptionCreate(BaseModel):
    profile_name: str = Field(default="default", min_length=1, max_length=128)
    categories: list[str] = Field(default_factory=list)
    include_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    work_formats: list[str] = Field(default_factory=list)
    seniority_levels: list[str] = Field(default_factory=list)
    salary_min_usd: int | None = Field(default=None, ge=0)
    salary_min_rub: int | None = Field(default=None, ge=0)
    is_active: bool = True


class SubscriptionPatch(BaseModel):
    profile_name: str | None = Field(default=None, min_length=1, max_length=128)
    categories: list[str] | None = None
    include_keywords: list[str] | None = None
    exclude_keywords: list[str] | None = None
    skills: list[str] | None = None
    locations: list[str] | None = None
    work_formats: list[str] | None = None
    seniority_levels: list[str] | None = None
    salary_min_usd: int | None = Field(default=None, ge=0)
    salary_min_rub: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    profile_name: str
    is_active: bool
    categories: list[str]
    include_keywords: list[str]
    exclude_keywords: list[str]
    skills: list[str]
    locations: list[str]
    work_formats: list[str]
    seniority_levels: list[str]
    salary_min_usd: int | None
    salary_min_rub: int | None
    created_at: datetime
    updated_at: datetime


class PreferenceClickIn(BaseModel):
    vacancy_id: int = Field(..., gt=0)
    click_source: str | None = None
