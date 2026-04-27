"""Shared SQLAlchemy models. Imported by Alembic env.py via Base.metadata.

Phase 0 keeps this minimal — only the Base export. Phase 1 will add Source,
RawMessage, etc. Plan 03 of Phase 0 adds the SourceChannel model needed for
the seed script.
"""
from shared.database import Base

__all__ = ["Base"]
