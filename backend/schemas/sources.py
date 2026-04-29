"""Pydantic request/response models for /api/sources."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SourceCreate(BaseModel):
    username: str = Field(..., min_length=1, max_length=255)
    title: str | None = Field(default=None, max_length=512)


class SourceUpdate(BaseModel):
    is_active: bool | None = None
    title: str | None = Field(default=None, max_length=512)


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int | None
    username: str
    title: str | None
    is_active: bool
    last_message_id: int | None
    last_checked_at: datetime | None
    next_poll_at: datetime | None
    flood_wait_until: datetime | None
    created_at: datetime
    updated_at: datetime


class BackfillRequest(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=1000)
