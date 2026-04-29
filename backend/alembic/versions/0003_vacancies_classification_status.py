"""add classification_status to raw_messages and create vacancies

Revision ID: 0003_vacancies_classification_status
Revises: 0002_sources_raw_messages
Create Date: 2026-04-29 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0003_vacancies_classification_status"
down_revision: Union[str, None] = "0002_sources_raw_messages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    classification_status_enum = postgresql.ENUM(
        "pending", "classified", "skipped",
        name="classification_status_enum",
        create_type=False,
    )
    classification_status_enum.create(op.get_bind(), checkfirst=True)

    op.add_column(
        "raw_messages",
        sa.Column(
            "classification_status",
            classification_status_enum,
            nullable=False,
            server_default="pending",
        ),
    )
    op.create_index(
        "ix_raw_messages_classification_status",
        "raw_messages",
        ["classification_status"],
    )

    vacancy_status_enum = postgresql.ENUM(
        "new", "active", "archived", "rejected",
        name="vacancy_status_enum",
        create_type=False,
    )
    vacancy_status_enum.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "vacancies",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("raw_message_id", sa.Integer(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("fingerprint", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            vacancy_status_enum,
            nullable=False,
            server_default="new",
        ),
        sa.Column("title", sa.String(length=512), nullable=True),
        sa.Column("company", sa.String(length=512), nullable=True),
        sa.Column("seniority", sa.String(length=64), nullable=True),
        sa.Column("work_format", sa.String(length=32), nullable=True),
        sa.Column("location", sa.String(length=255), nullable=True),
        sa.Column("salary_min", sa.Integer(), nullable=True),
        sa.Column("salary_max", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=True),
        sa.Column("skills", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("contact", sa.String(length=255), nullable=True),
        sa.Column("apply_url", sa.Text(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["raw_message_id"], ["raw_messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("fingerprint", name="uq_vacancies_fingerprint"),
    )
    op.create_index("ix_vacancies_raw_message_id", "vacancies", ["raw_message_id"])
    op.create_index("ix_vacancies_source_id", "vacancies", ["source_id"])
    op.create_index("ix_vacancies_fingerprint", "vacancies", ["fingerprint"])
    op.create_index("ix_vacancies_status", "vacancies", ["status"])


def downgrade() -> None:
    op.drop_index("ix_vacancies_status", table_name="vacancies")
    op.drop_index("ix_vacancies_fingerprint", table_name="vacancies")
    op.drop_index("ix_vacancies_source_id", table_name="vacancies")
    op.drop_index("ix_vacancies_raw_message_id", table_name="vacancies")
    op.drop_table("vacancies")
    sa.Enum(name="vacancy_status_enum").drop(op.get_bind(), checkfirst=True)

    op.drop_index("ix_raw_messages_classification_status", table_name="raw_messages")
    op.drop_column("raw_messages", "classification_status")
    sa.Enum(name="classification_status_enum").drop(op.get_bind(), checkfirst=True)
