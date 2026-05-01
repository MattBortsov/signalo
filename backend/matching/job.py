"""Subscription matching job (MAT-01..MAT-04)."""
from __future__ import annotations

from dataclasses import dataclass

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.matching.preferences import preference_score_bonus
from shared.config import get_settings
from shared.models import (
    DeliveryLog,
    DeliveryQueue,
    OpportunityCategory,
    Subscription,
    User,
    Vacancy,
    VacancyStatus,
)

log = structlog.get_logger()

USD_CURRENCY = "USD"
RUB_CURRENCY = "RUB"
VACANCY_BATCH_ORDER_FIELD = Vacancy.id
SOFT_MATCH_MIN_SCORE = 1
CATEGORY_CRITERIA_PREFIX = "category"
SOFT_CRITERIA_PREFIX = "soft"


@dataclass
class MatchingCycleResult:
    processed_vacancies: int = 0
    enqueued: int = 0
    skipped_by_filters: int = 0
    skipped_existing_delivery: int = 0
    skipped_ineligible_subscription: int = 0
    vacancies_activated: int = 0


def _to_lower_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    return [value.strip().lower() for value in values if value and value.strip()]


def _vacancy_text_blob(vacancy: Vacancy) -> str:
    skills = " ".join([s for s in (vacancy.skills or []) if isinstance(s, str)])
    return " ".join(
        [
            vacancy.title or "",
            vacancy.company or "",
            vacancy.location or "",
            vacancy.seniority or "",
            vacancy.work_format or "",
            vacancy.raw_text or "",
            skills,
        ]
    ).lower()


def _has_active_filters(subscription: Subscription) -> bool:
    return any(
        [
            bool(_to_lower_list(subscription.categories)),
            bool(_to_lower_list(subscription.include_keywords)),
            bool(_to_lower_list(subscription.exclude_keywords)),
            bool(_to_lower_list(subscription.skills)),
            bool(_to_lower_list(subscription.locations)),
            bool(_to_lower_list(subscription.work_formats)),
            bool(_to_lower_list(subscription.seniority_levels)),
            subscription.salary_min_usd is not None,
            subscription.salary_min_rub is not None,
        ]
    )


async def _match_subscription(
    db: AsyncSession,
    *,
    vacancy: Vacancy,
    subscription: Subscription,
    user_id: int,
) -> tuple[bool, list[str]]:
    hard_criteria: list[str] = []
    soft_criteria: list[str] = []
    text_blob = _vacancy_text_blob(vacancy)
    soft_score = 0

    include_keywords = _to_lower_list(subscription.include_keywords)
    if include_keywords:
        include_hits = [keyword for keyword in include_keywords if keyword in text_blob]
        if not include_hits:
            return False, []
        hard_criteria.append("include_keywords")
        soft_score += len(include_hits)
        soft_criteria.append(f"{SOFT_CRITERIA_PREFIX}:keyword_overlap={len(include_hits)}")

    exclude_keywords = _to_lower_list(subscription.exclude_keywords)
    if exclude_keywords and any(keyword in text_blob for keyword in exclude_keywords):
        return False, []

    skills = _to_lower_list(subscription.skills)
    if skills:
        vacancy_skills = _to_lower_list(vacancy.skills if isinstance(vacancy.skills, list) else [])
        skill_hits = [skill for skill in skills if skill in vacancy_skills or skill in text_blob]
        if not skill_hits:
            return False, []
        hard_criteria.append("skills")
        soft_score += len(skill_hits)
        soft_criteria.append(f"{SOFT_CRITERIA_PREFIX}:skill_overlap={len(skill_hits)}")

    locations = _to_lower_list(subscription.locations)
    if locations:
        vacancy_location = (vacancy.location or "").lower()
        if not vacancy_location or not any(location in vacancy_location for location in locations):
            return False, []
        hard_criteria.append("locations")

    work_formats = _to_lower_list(subscription.work_formats)
    if work_formats:
        vacancy_work_format = (vacancy.work_format or "").lower()
        if vacancy_work_format not in work_formats:
            return False, []
        hard_criteria.append("work_formats")

    seniority_levels = _to_lower_list(subscription.seniority_levels)
    if seniority_levels:
        vacancy_seniority = (vacancy.seniority or "").lower()
        if vacancy_seniority not in seniority_levels:
            return False, []
        hard_criteria.append("seniority_levels")

    # Phase decision: salary filter applies only for vacancies with known salary in the same currency.
    if vacancy.salary_min is not None and vacancy.currency is not None:
        vacancy_currency = vacancy.currency.upper()
        if vacancy_currency == USD_CURRENCY and subscription.salary_min_usd is not None:
            if vacancy.salary_min < subscription.salary_min_usd:
                return False, []
            hard_criteria.append("salary_min_usd")
        elif vacancy_currency == RUB_CURRENCY and subscription.salary_min_rub is not None:
            if vacancy.salary_min < subscription.salary_min_rub:
                return False, []
            hard_criteria.append("salary_min_rub")

    categories = _to_lower_list(subscription.categories)
    vacancy_category = (vacancy.opportunity_category or OpportunityCategory.job.value).lower()
    if categories and vacancy_category in categories:
        soft_score += 2
        soft_criteria.append(f"{CATEGORY_CRITERIA_PREFIX}:{vacancy_category}")

    soft_score += await preference_score_bonus(
        db,
        user_id=user_id,
        vacancy=vacancy,
        normalized_subscription_skills=skills,
    )
    if soft_score > 0:
        soft_criteria.append(f"{SOFT_CRITERIA_PREFIX}:score={soft_score}")

    # If only categories are configured, require category alignment.
    if categories and not hard_criteria and vacancy_category not in categories:
        return False, []
    if not hard_criteria and soft_score < SOFT_MATCH_MIN_SCORE:
        return False, []
    return True, hard_criteria + soft_criteria


async def run_matching_cycle(db: AsyncSession) -> MatchingCycleResult:
    settings = get_settings()
    result = MatchingCycleResult()

    vacancies_stmt = (
        select(Vacancy)
        .where(Vacancy.status == VacancyStatus.new)
        .order_by(VACANCY_BATCH_ORDER_FIELD.asc())
        .limit(settings.matching_batch_size)
    )
    vacancies_rows = await db.execute(vacancies_stmt)
    vacancies = vacancies_rows.scalars().all()

    subscriptions_rows = await db.execute(
        select(Subscription, User).join(User, User.id == Subscription.user_id).where(Subscription.is_active.is_(True))
    )
    subscription_pairs = subscriptions_rows.all()

    for vacancy in vacancies:
        result.processed_vacancies += 1
        for subscription, user in subscription_pairs:
            if not _has_active_filters(subscription):
                result.skipped_ineligible_subscription += 1
                continue
            matches, matched_criteria = await _match_subscription(
                db,
                vacancy=vacancy,
                subscription=subscription,
                user_id=user.id,
            )
            if not matches:
                result.skipped_by_filters += 1
                continue

            existing_log = await db.execute(
                select(DeliveryLog.id)
                .where(DeliveryLog.user_id == user.id)
                .where(DeliveryLog.vacancy_id == vacancy.id)
            )
            if existing_log.scalar_one_or_none() is not None:
                result.skipped_existing_delivery += 1
                continue

            existing_queue = await db.execute(
                select(DeliveryQueue.id)
                .where(DeliveryQueue.user_id == user.id)
                .where(DeliveryQueue.vacancy_id == vacancy.id)
            )
            if existing_queue.scalar_one_or_none() is not None:
                result.skipped_existing_delivery += 1
                continue

            try:
                async with db.begin_nested():
                    db.add(
                        DeliveryQueue(
                            user_id=user.id,
                            vacancy_id=vacancy.id,
                            matched_criteria=matched_criteria,
                        )
                    )
                    await db.flush()
                result.enqueued += 1
            except IntegrityError:
                result.skipped_existing_delivery += 1

        vacancy.status = VacancyStatus.active
        result.vacancies_activated += 1

    await db.commit()
    log.info(
        "matching.cycle_summary",
        processed_vacancies=result.processed_vacancies,
        enqueued=result.enqueued,
        skipped_by_filters=result.skipped_by_filters,
        skipped_existing_delivery=result.skipped_existing_delivery,
        skipped_ineligible_subscription=result.skipped_ineligible_subscription,
        vacancies_activated=result.vacancies_activated,
    )
    return result
