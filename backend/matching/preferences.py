"""Preference signals shared across opportunity categories."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import PreferenceSignal, Vacancy

CLICK_SIGNAL = "click"
CATEGORY_MATCH_BONUS = 2
SKILLS_OVERLAP_BONUS = 1


async def record_click_signal(
    db: AsyncSession,
    *,
    user_id: int,
    vacancy_id: int,
    signal_meta: dict | None = None,
) -> PreferenceSignal:
    signal = PreferenceSignal(
        user_id=user_id,
        vacancy_id=vacancy_id,
        signal_type=CLICK_SIGNAL,
        signal_meta=signal_meta or {},
    )
    db.add(signal)
    await db.commit()
    await db.refresh(signal)
    return signal


async def preference_score_bonus(
    db: AsyncSession,
    *,
    user_id: int,
    vacancy: Vacancy,
    normalized_subscription_skills: list[str],
) -> int:
    bonus = 0
    category_clicks = await db.execute(
        select(func.count(PreferenceSignal.id))
        .join(Vacancy, Vacancy.id == PreferenceSignal.vacancy_id)
        .where(PreferenceSignal.user_id == user_id)
        .where(PreferenceSignal.signal_type == CLICK_SIGNAL)
        .where(Vacancy.opportunity_category == vacancy.opportunity_category)
    )
    if (category_clicks.scalar_one() or 0) > 0:
        bonus += CATEGORY_MATCH_BONUS

    if normalized_subscription_skills:
        clicked_skills_rows = await db.execute(
            select(Vacancy.skills)
            .join(PreferenceSignal, PreferenceSignal.vacancy_id == Vacancy.id)
            .where(PreferenceSignal.user_id == user_id)
            .where(PreferenceSignal.signal_type == CLICK_SIGNAL)
            .limit(20)
        )
        clicked_skill_set: set[str] = set()
        for row in clicked_skills_rows.scalars().all():
            if isinstance(row, list):
                for skill in row:
                    if isinstance(skill, str) and skill.strip():
                        clicked_skill_set.add(skill.strip().lower())
        if clicked_skill_set.intersection(normalized_subscription_skills):
            bonus += SKILLS_OVERLAP_BONUS
    return bonus
