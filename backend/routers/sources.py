"""Admin CRUD for Telegram source channels (SRC-01, SRC-02, SRC-03, SRC-04)."""
from __future__ import annotations

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.deps import get_db, require_admin
from backend.ingestion.poller import poll_source
from backend.ingestion.telethon_client import build_telethon_client
from backend.schemas.sources import BackfillRequest, SourceCreate, SourceOut, SourceUpdate
from shared.models import Source

log = structlog.get_logger()
router = APIRouter(prefix="/api/sources", tags=["sources"])


def _envelope(data):
    return {"data": data, "error": None}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_source(
    body: SourceCreate,
    admin_id: int = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """SRC-01: admin creates a new source channel by username."""
    source = Source(username=body.username, title=body.title, is_active=True)
    db.add(source)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"source {body.username} already exists")
    await db.refresh(source)
    log.info("source.created", source_id=source.id, username=source.username, admin_id=admin_id)
    return _envelope(SourceOut.model_validate(source).model_dump(mode="json"))


@router.get("")
async def list_sources(
    admin_id: int = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """SRC-04: admin lists all sources with stored metadata."""
    result = await db.execute(select(Source).order_by(Source.id))
    rows = result.scalars().all()
    return _envelope([SourceOut.model_validate(r).model_dump(mode="json") for r in rows])


@router.patch("/{source_id}")
async def update_source(
    source_id: int,
    body: SourceUpdate,
    admin_id: int = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """SRC-02: admin activates or deactivates a source."""
    result = await db.execute(select(Source).where(Source.id == source_id))
    source = result.scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail="source not found")
    if body.is_active is not None:
        source.is_active = body.is_active
    if body.title is not None:
        source.title = body.title
    await db.commit()
    await db.refresh(source)
    log.info(
        "source.updated",
        source_id=source.id,
        is_active=source.is_active,
        admin_id=admin_id,
    )
    return _envelope(SourceOut.model_validate(source).model_dump(mode="json"))


@router.delete("/{source_id}")
async def delete_source(
    source_id: int,
    admin_id: int = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin removes a source (cascades to raw_messages via FK ondelete=CASCADE)."""
    result = await db.execute(select(Source).where(Source.id == source_id))
    source = result.scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail="source not found")
    await db.delete(source)
    await db.commit()
    log.info("source.deleted", source_id=source_id, admin_id=admin_id)
    return _envelope({"deleted": True, "id": source_id})


@router.post("/{source_id}/backfill")
async def backfill_source(
    source_id: int,
    body: BackfillRequest | None = None,
    admin_id: int = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """SRC-03: admin triggers a manual backfill of last N messages.

    Calls poll_source synchronously and returns the JobRunResult so the
    admin sees fetched / duplicates / retry counts in the response.

    body.limit: optional override of settings.poller_backfill_default
                (capped at 1000 via schema validation).
    """
    result = await db.execute(select(Source).where(Source.id == source_id))
    source = result.scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail="source not found")
    backfill_limit = body.limit if body else None
    async with build_telethon_client() as client:
        job = await poll_source(source, client, db, backfill_limit=backfill_limit)
    log.info(
        "source.backfill_triggered",
        source_id=source_id,
        admin_id=admin_id,
        job_run_id=job.job_run_id,
        messages_fetched=job.messages_fetched,
        duplicates_skipped=job.duplicates_skipped,
    )
    return _envelope(job.to_dict())
