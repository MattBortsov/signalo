"""add opportunity categories, multi-profile subscriptions, preferences

Revision ID: 0005_opportunity_categories_preferences
Revises: 0004_users_subscriptions_delivery
Create Date: 2026-04-30 00:00:01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0005_opportunity_categories_preferences"
down_revision: Union[str, None] = "0004_users_subscriptions_delivery"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "vacancies",
        sa.Column("opportunity_category", sa.String(length=64), nullable=False, server_default="job"),
    )
    op.create_index("ix_vacancies_opportunity_category", "vacancies", ["opportunity_category"])

    op.add_column(
        "subscriptions",
        sa.Column("profile_name", sa.String(length=128), nullable=False, server_default="default"),
    )
    op.add_column(
        "subscriptions",
        sa.Column("categories", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
    )
    op.drop_constraint("uq_subscriptions_user_id", "subscriptions", type_="unique")
    op.create_unique_constraint(
        "uq_subscriptions_user_profile_name",
        "subscriptions",
        ["user_id", "profile_name"],
    )

    op.create_unique_constraint(
        "uq_delivery_queue_user_vacancy",
        "delivery_queue",
        ["user_id", "vacancy_id"],
    )

    op.create_table(
        "preference_signals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("signal_type", sa.String(length=32), nullable=False, server_default="click"),
        sa.Column("signal_meta", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_preference_signals_user_id", "preference_signals", ["user_id"])
    op.create_index("ix_preference_signals_vacancy_id", "preference_signals", ["vacancy_id"])


def downgrade() -> None:
    op.drop_index("ix_preference_signals_vacancy_id", table_name="preference_signals")
    op.drop_index("ix_preference_signals_user_id", table_name="preference_signals")
    op.drop_table("preference_signals")

    op.drop_constraint("uq_delivery_queue_user_vacancy", "delivery_queue", type_="unique")
    op.drop_constraint("uq_subscriptions_user_profile_name", "subscriptions", type_="unique")
    op.create_unique_constraint("uq_subscriptions_user_id", "subscriptions", ["user_id"])
    op.drop_column("subscriptions", "categories")
    op.drop_column("subscriptions", "profile_name")

    op.drop_index("ix_vacancies_opportunity_category", table_name="vacancies")
    op.drop_column("vacancies", "opportunity_category")
