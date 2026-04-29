"""create sources and raw_messages tables

Revision ID: 0002_sources_raw_messages
Revises: 0001_source_channels
Create Date: 2026-04-27 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0002_sources_raw_messages"
down_revision: Union[str, None] = "0001_source_channels"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sources",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("channel_id", sa.BigInteger(), nullable=True),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("access_hash", sa.BigInteger(), nullable=True),
        sa.Column("last_message_id", sa.BigInteger(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_poll_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("flood_wait_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("session_string", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("username", name="uq_sources_username"),
        sa.UniqueConstraint("channel_id", name="uq_sources_channel_id"),
    )
    op.create_index("ix_sources_channel_id", "sources", ["channel_id"])
    op.create_index("ix_sources_username", "sources", ["username"])
    op.create_index("ix_sources_is_active", "sources", ["is_active"])
    op.create_index("ix_sources_next_poll_at", "sources", ["next_poll_at"])

    op.create_table(
        "raw_messages",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("grouped_id", sa.BigInteger(), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("source_id", "telegram_message_id", name="uq_raw_messages_source_msg"),
    )
    op.create_index("ix_raw_messages_source_id", "raw_messages", ["source_id"])
    op.create_index("ix_raw_messages_fetched_at", "raw_messages", ["fetched_at"])
    op.create_index("ix_raw_messages_grouped_id", "raw_messages", ["grouped_id"])


def downgrade() -> None:
    op.drop_index("ix_raw_messages_grouped_id", table_name="raw_messages")
    op.drop_index("ix_raw_messages_fetched_at", table_name="raw_messages")
    op.drop_index("ix_raw_messages_source_id", table_name="raw_messages")
    op.drop_table("raw_messages")
    op.drop_index("ix_sources_next_poll_at", table_name="sources")
    op.drop_index("ix_sources_is_active", table_name="sources")
    op.drop_index("ix_sources_username", table_name="sources")
    op.drop_index("ix_sources_channel_id", table_name="sources")
    op.drop_table("sources")
