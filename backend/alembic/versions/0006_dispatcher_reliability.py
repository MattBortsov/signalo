"""dispatcher reliability: digest_schedule + retry_count columns

Revision ID: 0006_dispatcher_reliability
Revises: 0005_opportunity_categories_preferences
Create Date: 2026-04-30 23:20:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_dispatcher_reliability"
down_revision: Union[str, None] = "0005_opportunity_categories_preferences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("digest_schedule", sa.Text(), nullable=False, server_default="09:00,21:00"),
    )
    op.add_column(
        "delivery_queue",
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("delivery_queue", "retry_count")
    op.drop_column("users", "digest_schedule")
