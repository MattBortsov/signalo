"""Admin read API for vacancies (VAC-01 verification surface)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.deps import get_db, require_admin
from backend.schemas.vacancies import VacancyOut
from shared.models import Vacancy, VacancyStatus

router = APIRouter(prefix="/api/vacancies", tags=["vacancies"])


def _envelope(data):
    return {"data": data, "error": None}


@router.get("")
async def list_vacancies(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_id: int = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Vacancy).order_by(Vacancy.id.desc()).limit(limit).offset(offset)
    if status_filter is not None:
        try:
            parsed_status = VacancyStatus(status_filter)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"invalid status: {status_filter}",
            )
        stmt = (
            select(Vacancy)
            .where(Vacancy.status == parsed_status)
            .order_by(Vacancy.id.desc())
            .limit(limit)
            .offset(offset)
        )
    result = await db.execute(stmt)
    rows = result.scalars().all()
    return _envelope([VacancyOut.model_validate(r).model_dump(mode="json") for r in rows])


@router.get("/{vacancy_id}")
async def get_vacancy(
    vacancy_id: int,
    admin_id: int = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Vacancy).where(Vacancy.id == vacancy_id))
    v = result.scalar_one_or_none()
    if v is None:
        raise HTTPException(status_code=404, detail="vacancy not found")
    return _envelope(VacancyOut.model_validate(v).model_dump(mode="json"))
