"""Shared SQLAlchemy models. Imported by Alembic env.py via Base.metadata.

Phase 0 introduces SourceChannel — the minimum table needed to bootstrap
the system via `python manage.py seed`. Phase 1 expands to sources,
raw_messages, telegram_sessions, etc.
"""
import enum
from datetime import datetime
from sqlalchemy import ARRAY, BigInteger, Boolean, DateTime, Enum as SAEnum, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func, true as sa_true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.database import Base

__all__ = [
    "Base", "SourceChannel", "Source", "RawMessage", "ClassificationStatus", "VacancyStatus", "Vacancy",
    "OpportunityCategory", "User", "Subscription", "DeliveryQueue", "DeliveryLog", "PreferenceSignal",
]


class ClassificationStatus(str, enum.Enum):
    pending = "pending"
    classified = "classified"
    skipped = "skipped"


class VacancyStatus(str, enum.Enum):
    new = "new"
    active = "active"
    archived = "archived"
    rejected = "rejected"


class OpportunityCategory(str, enum.Enum):
    job = "job"
    freelancer = "freelancer"
    blogger_opportunities = "blogger_opportunities"


class SourceChannel(Base):
    __tablename__ = "source_channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="true", index=True)
    last_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Source(Base):
    """Extended channel metadata used by the Phase 1 poller.

    Separate from Phase 0 SourceChannel which stays untouched per 00-03 decision.
    Tracks per-source Telethon session, access hash cache, poll scheduling, and
    FloodWait state so process restarts do not lose accumulated backoff.
    """
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, unique=True, index=True)
    username: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true", index=True)
    access_hash: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    flood_wait_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    session_string: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    raw_messages: Mapped[list["RawMessage"]] = relationship(back_populates="source", cascade="all, delete-orphan")


class RawMessage(Base):
    """Raw Telegram message payload stored before classification."""
    __tablename__ = "raw_messages"
    __table_args__ = (
        UniqueConstraint("source_id", "telegram_message_id", name="uq_raw_messages_source_msg"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    grouped_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    classification_status: Mapped[ClassificationStatus] = mapped_column(
        SAEnum(ClassificationStatus, name="classification_status_enum", native_enum=True, create_type=False),
        nullable=False,
        default=ClassificationStatus.pending,
        server_default="pending",
        index=True,
    )

    source: Mapped["Source"] = relationship(back_populates="raw_messages")


class Vacancy(Base):
    __tablename__ = "vacancies"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_vacancies_fingerprint"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    raw_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("raw_messages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    fingerprint: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[VacancyStatus] = mapped_column(
        SAEnum(VacancyStatus, name="vacancy_status_enum", native_enum=True, create_type=False),
        nullable=False,
        default=VacancyStatus.new,
        server_default="new",
        index=True,
    )
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    company: Mapped[str | None] = mapped_column(String(512), nullable=True)
    seniority: Mapped[str | None] = mapped_column(String(64), nullable=True)
    work_format: Mapped[str | None] = mapped_column(String(32), nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    salary_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    skills: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    contact: Mapped[str | None] = mapped_column(String(255), nullable=True)
    apply_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    opportunity_category: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=OpportunityCategory.job.value, index=True
    )
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    raw_message: Mapped["RawMessage | None"] = relationship(
        "RawMessage", foreign_keys=[raw_message_id], lazy="select"
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("telegram_user_id", name="uq_users_telegram_user_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, server_default="en")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="UTC")
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_true())
    delivery_mode: Mapped[str] = mapped_column(String(16), nullable=False, server_default="instant")  # instant|digest
    digest_schedule: Mapped[str] = mapped_column(String(64), nullable=False, server_default="09:00,21:00")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Subscription(Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("user_id", "profile_name", name="uq_subscriptions_user_profile_name"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_true())
    profile_name: Mapped[str] = mapped_column(String(128), nullable=False, server_default="default")
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    include_keywords: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    exclude_keywords: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    skills: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    locations: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    work_formats: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    seniority_levels: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    salary_min_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_min_rub: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class DeliveryQueue(Base):
    __tablename__ = "delivery_queue"
    __table_args__ = (
        UniqueConstraint("user_id", "vacancy_id", name="uq_delivery_queue_user_vacancy"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    matched_criteria: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending", index=True)  # pending|sent|failed
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    vacancy: Mapped["Vacancy"] = relationship("Vacancy", foreign_keys=[vacancy_id], lazy="select")
    user: Mapped["User"] = relationship("User", foreign_keys=[user_id], lazy="select")


class DeliveryLog(Base):
    __tablename__ = "delivery_log"
    __table_args__ = (
        UniqueConstraint("user_id", "vacancy_id", name="uq_delivery_log_user_vacancy"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    delivered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PreferenceSignal(Base):
    __tablename__ = "preference_signals"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False, index=True)
    signal_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="click")
    signal_meta: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
