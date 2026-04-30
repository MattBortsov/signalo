from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.deps import get_db
from backend.schemas.users import UserCreate, UserOut
from shared.models import User

router = APIRouter(prefix="/api/users", tags=["users"])


def _envelope(data):
    return {"data": data, "error": None}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_or_get_user(
    payload: UserCreate,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.telegram_user_id == payload.telegram_user_id))
    existing = result.scalar_one_or_none()
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return _envelope(UserOut.model_validate(existing).model_dump(mode="json"))
    user = User(
        telegram_user_id=payload.telegram_user_id,
        username=payload.username,
        language=payload.language,
        timezone=payload.timezone,
        delivery_mode=payload.delivery_mode,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return _envelope(UserOut.model_validate(user).model_dump(mode="json"))


@router.delete("/{telegram_user_id}")
async def delete_user(telegram_user_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.telegram_user_id == telegram_user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    await db.delete(user)
    await db.commit()
    return _envelope({"deleted": True})
