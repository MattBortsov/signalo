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
