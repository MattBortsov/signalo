from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.deps import get_db
from backend.schemas.users import (
    PreferenceClickIn,
    SubscriptionCreate,
    SubscriptionOut,
    SubscriptionPatch,
    UserCreate,
    UserOut,
)
from backend.matching.preferences import record_click_signal
from shared.models import Subscription, User, Vacancy

router = APIRouter(prefix="/api/users", tags=["users"])


def _envelope(data):
    return {"data": data, "error": None}


async def _get_user_by_telegram_id(
    db: AsyncSession, telegram_user_id: int
) -> User:
    result = await db.execute(
        select(User).where(User.telegram_user_id == telegram_user_id)
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    return user


async def _get_subscription_by_user_id(
    db: AsyncSession, user_id: int
) -> Subscription | None:
    result = await db.execute(
        select(Subscription).where(Subscription.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def _get_subscription_by_id_for_user(
    db: AsyncSession,
    *,
    user_id: int,
    subscription_id: int,
) -> Subscription | None:
    result = await db.execute(
        select(Subscription)
        .where(Subscription.user_id == user_id)
        .where(Subscription.id == subscription_id)
    )
    return result.scalar_one_or_none()


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_or_get_user(
    payload: UserCreate,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(User).where(User.telegram_user_id == payload.telegram_user_id)
    )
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
    user = await _get_user_by_telegram_id(db, telegram_user_id)
    await db.delete(user)
    await db.commit()
    return _envelope({"deleted": True})


@router.post("/{telegram_user_id}/subscription", status_code=status.HTTP_201_CREATED)
async def create_subscription(
    telegram_user_id: int,
    payload: SubscriptionCreate,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user_by_telegram_id(db, telegram_user_id)
    subscription = Subscription(
        user_id=user.id,
        profile_name=payload.profile_name,
        is_active=payload.is_active,
        categories=payload.categories,
        include_keywords=payload.include_keywords,
        exclude_keywords=payload.exclude_keywords,
        skills=payload.skills,
        locations=payload.locations,
        work_formats=payload.work_formats,
        seniority_levels=payload.seniority_levels,
        salary_min_usd=payload.salary_min_usd,
        salary_min_rub=payload.salary_min_rub,
    )
    db.add(subscription)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="subscription already exists")
    await db.refresh(subscription)
    payload_out = SubscriptionOut.model_validate(subscription).model_dump(mode="json")
    return _envelope(payload_out)


@router.get("/{telegram_user_id}/subscription")
async def get_subscription(telegram_user_id: int, db: AsyncSession = Depends(get_db)):
    user = await _get_user_by_telegram_id(db, telegram_user_id)
    subscription = await _get_subscription_by_user_id(db, user.id)
    if subscription is None:
        raise HTTPException(status_code=404, detail="subscription not found")
    payload_out = SubscriptionOut.model_validate(subscription).model_dump(mode="json")
    return _envelope(payload_out)


@router.patch("/{telegram_user_id}/subscription")
async def patch_subscription(
    telegram_user_id: int,
    payload: SubscriptionPatch,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user_by_telegram_id(db, telegram_user_id)
    subscription = await _get_subscription_by_user_id(db, user.id)
    if subscription is None:
        raise HTTPException(status_code=404, detail="subscription not found")
    patch_data = payload.model_dump(exclude_unset=True)
    for field, value in patch_data.items():
        setattr(subscription, field, value)
    await db.commit()
    await db.refresh(subscription)
    payload_out = SubscriptionOut.model_validate(subscription).model_dump(mode="json")
    return _envelope(payload_out)


@router.post("/{telegram_user_id}/subscriptions", status_code=status.HTTP_201_CREATED)
async def create_subscription_profile(
    telegram_user_id: int,
    payload: SubscriptionCreate,
    db: AsyncSession = Depends(get_db),
):
    return await create_subscription(telegram_user_id, payload, db)


@router.get("/{telegram_user_id}/subscriptions")
async def list_subscription_profiles(
    telegram_user_id: int,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user_by_telegram_id(db, telegram_user_id)
    rows = await db.execute(
        select(Subscription)
        .where(Subscription.user_id == user.id)
        .order_by(Subscription.id.asc())
    )
    profiles = rows.scalars().all()
    return _envelope(
        [SubscriptionOut.model_validate(row).model_dump(mode="json") for row in profiles]
    )


@router.patch("/{telegram_user_id}/subscriptions/{subscription_id}")
async def patch_subscription_profile(
    telegram_user_id: int,
    subscription_id: int,
    payload: SubscriptionPatch,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user_by_telegram_id(db, telegram_user_id)
    subscription = await _get_subscription_by_id_for_user(
        db,
        user_id=user.id,
        subscription_id=subscription_id,
    )
    if subscription is None:
        raise HTTPException(status_code=404, detail="subscription not found")
    patch_data = payload.model_dump(exclude_unset=True)
    for field, value in patch_data.items():
        setattr(subscription, field, value)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="subscription already exists")
    await db.refresh(subscription)
    return _envelope(SubscriptionOut.model_validate(subscription).model_dump(mode="json"))


@router.post("/{telegram_user_id}/preferences/click")
async def record_preference_click(
    telegram_user_id: int,
    payload: PreferenceClickIn,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user_by_telegram_id(db, telegram_user_id)
    vacancy = await db.get(Vacancy, payload.vacancy_id)
    if vacancy is None:
        raise HTTPException(status_code=404, detail="vacancy not found")
    signal = await record_click_signal(
        db,
        user_id=user.id,
        vacancy_id=vacancy.id,
        signal_meta={"click_source": payload.click_source or "bot"},
    )
    return _envelope(
        {
            "signal_id": signal.id,
            "user_id": signal.user_id,
            "vacancy_id": signal.vacancy_id,
            "signal_type": signal.signal_type,
        }
    )
