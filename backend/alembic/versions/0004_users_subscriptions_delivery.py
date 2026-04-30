"""create users, subscriptions, delivery_queue, delivery_log

Revision ID: 0004_users_subscriptions_delivery
Revises: 0003_vacancies_classification_status
Create Date: 2026-04-30 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0004_users_subscriptions_delivery"
down_revision: Union[str, None] = "0003_vacancies_classification_status"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("notifications_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("delivery_mode", sa.String(length=16), nullable=False, server_default="instant"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("telegram_user_id", name="uq_users_telegram_user_id"),
    )
    op.create_index("ix_users_telegram_user_id", "users", ["telegram_user_id"])

    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("include_keywords", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("exclude_keywords", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("skills", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("locations", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("work_formats", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("seniority_levels", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("salary_min_usd", sa.Integer(), nullable=True),
        sa.Column("salary_min_rub", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", name="uq_subscriptions_user_id"),
    )
    op.create_index("ix_subscriptions_user_id", "subscriptions", ["user_id"])

    op.create_table(
        "delivery_queue",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("matched_criteria", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_delivery_queue_user_id", "delivery_queue", ["user_id"])
    op.create_index("ix_delivery_queue_vacancy_id", "delivery_queue", ["vacancy_id"])
    op.create_index("ix_delivery_queue_status", "delivery_queue", ["status"])

    op.create_table(
        "delivery_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "vacancy_id", name="uq_delivery_log_user_vacancy"),
    )
    op.create_index("ix_delivery_log_user_id", "delivery_log", ["user_id"])
    op.create_index("ix_delivery_log_vacancy_id", "delivery_log", ["vacancy_id"])


def downgrade() -> None:
    op.drop_table("delivery_log")
    op.drop_table("delivery_queue")
    op.drop_table("subscriptions")
    op.drop_table("users")
