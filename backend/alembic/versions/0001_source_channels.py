"""create source_channels table

Revision ID: 0001_source_channels
Revises:
Create Date: 2026-04-27 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_source_channels"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "source_channels",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("channel_id", sa.BigInteger(), nullable=True),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_message_id", sa.BigInteger(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("username", name="uq_source_channels_username"),
    )
    op.create_index("ix_source_channels_channel_id", "source_channels", ["channel_id"])
    op.create_index("ix_source_channels_username", "source_channels", ["username"])
    op.create_index("ix_source_channels_is_active", "source_channels", ["is_active"])


def downgrade() -> None:
    op.drop_index("ix_source_channels_is_active", table_name="source_channels")
    op.drop_index("ix_source_channels_username", table_name="source_channels")
    op.drop_index("ix_source_channels_channel_id", table_name="source_channels")
    op.drop_table("source_channels")
