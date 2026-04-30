"""Per-message classification pipeline (CLS-01..CLS-04, VAC-01..VAC-03).

Lifecycle of one raw_message:
  pending → (prefilter NOT_VACANCY) → classified, no vacancy row
  pending → (prefilter AMBIGUOUS) → Gemini call:
     err     → stays pending (next-cycle retry)
     ok+dup  → classified, no new vacancy (first-channel-wins, VAC-03)
     ok+new  → classified, new vacancy row (status=new or rejected by confidence)
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.classification.extraction import (
    GeminiExtractionError,
    VacancyExtraction,
    extract_vacancy,
)
from backend.classification.fingerprint import compute_fingerprint
from backend.classification.prefilter import PrefilterResult, classify_text
from shared.config import get_settings
from shared.models import (
    ClassificationStatus,
    OpportunityCategory,
    RawMessage,
    Vacancy,
    VacancyStatus,
)

__all__ = ["ClassificationJobResult", "classify_message", "run_classification_cycle"]

log = structlog.get_logger()


@dataclass
class ClassificationJobResult:
    job_run_id: str
    raw_message_id: int
    source_id: int | None
    action: str  # already_classified | not_vacancy | vacancy_created | duplicate_skipped | low_confidence_stored | gemini_error_pending
    vacancy_id: int | None = None
    confidence_score: float | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


async def _find_vacancy_by_fingerprint(db: AsyncSession, fp: str) -> Vacancy | None:
    res = await db.execute(select(Vacancy).where(Vacancy.fingerprint == fp))
    return res.scalar_one_or_none()


def _detect_opportunity_category(text: str | None) -> str:
    normalized = (text or "").lower()
    blogger_tokens = (
        "blogger",
        "influencer",
        "инфлюенсер",
        "блогер",
        "reels",
        "tiktok",
        "instagram",
        "youtube",
        "ugc",
    )
    freelancer_tokens = (
        "freelance",
        "part-time",
        "contract",
        "проектная",
        "подработка",
    )
    if any(token in normalized for token in blogger_tokens):
        return OpportunityCategory.blogger_opportunities.value
    if any(token in normalized for token in freelancer_tokens):
        return OpportunityCategory.freelancer.value
    return OpportunityCategory.job.value


def _build_vacancy_row(
    rm: RawMessage,
    extraction: VacancyExtraction,
    fingerprint: str,
    status: VacancyStatus,
) -> Vacancy:
    return Vacancy(
        raw_message_id=rm.id,
        source_id=rm.source_id,
        fingerprint=fingerprint,
        status=status,
        title=extraction.title,
        company=extraction.company,
        seniority=extraction.seniority,
        work_format=extraction.work_format,
        location=extraction.location,
        salary_min=extraction.salary_min,
        salary_max=extraction.salary_max,
        currency=extraction.currency,
        skills=list(extraction.skills) if extraction.skills else None,
        contact=extraction.contact,
        apply_url=extraction.apply_url,
        confidence_score=extraction.confidence_score,
        opportunity_category=_detect_opportunity_category(rm.text),
        raw_text=rm.text or "",
    )


async def classify_message(
    raw_message_id: int,
    db: AsyncSession,
    gemini_client=None,
) -> ClassificationJobResult:
    """Classify a single raw_message end-to-end. Never raises."""
    settings = get_settings()
    job_run_id = uuid.uuid4().hex
    result = ClassificationJobResult(
        job_run_id=job_run_id,
        raw_message_id=raw_message_id,
        source_id=None,
        action="not_vacancy",
    )

    try:
        rm = await db.get(RawMessage, raw_message_id)
        if rm is None:
            result.action = "not_vacancy"
            result.error = "raw_message_not_found"
            log.warning("classifier.cycle", **result.to_dict())
            return result

        result.source_id = rm.source_id

        if rm.classification_status != ClassificationStatus.pending:
            result.action = "already_classified"
            log.info("classifier.cycle", **result.to_dict())
            return result

        prefilter = classify_text(rm.text)
        if prefilter == PrefilterResult.NOT_VACANCY:
            rm.classification_status = ClassificationStatus.classified
            await db.commit()
            result.action = "not_vacancy"
            log.info("classifier.cycle", **result.to_dict())
            return result

        # AMBIGUOUS → call Gemini
        try:
            extraction = await extract_vacancy(rm.text or "", client=gemini_client)
        except GeminiExtractionError as exc:
            await db.rollback()
            result.action = "gemini_error_pending"
            result.error = str(exc)
            log.warning("classifier.gemini_error", **result.to_dict(), exc_info=True)
            return result

        result.confidence_score = extraction.confidence_score
        fp = compute_fingerprint(
            extraction.company, extraction.title, rm.text, extraction.contact
        )

        existing = await _find_vacancy_by_fingerprint(db, fp)
        if existing is not None:
            rm.classification_status = ClassificationStatus.classified
            await db.commit()
            result.action = "duplicate_skipped"
            result.vacancy_id = existing.id
            log.info("classifier.cycle", **result.to_dict())
            return result

        status = (
            VacancyStatus.rejected
            if extraction.confidence_score < settings.confidence_reject_threshold
            else VacancyStatus.new
        )
        vac = _build_vacancy_row(rm, extraction, fp, status)
        db.add(vac)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            # Race: another worker inserted the same fingerprint between check and flush.
            re_fetched_rm = await db.get(RawMessage, raw_message_id)
            existing = await _find_vacancy_by_fingerprint(db, fp)
            if existing is not None and re_fetched_rm is not None:
                re_fetched_rm.classification_status = ClassificationStatus.classified
                await db.commit()
                result.action = "duplicate_skipped"
                result.vacancy_id = existing.id
                log.info("classifier.cycle", **result.to_dict())
                return result
            # No existing found — re-raise as generic error path
            raise

        rm.classification_status = ClassificationStatus.classified
        await db.commit()
        await db.refresh(vac)
        result.vacancy_id = vac.id
        result.action = (
            "low_confidence_stored" if status == VacancyStatus.rejected else "vacancy_created"
        )
        log.info("classifier.cycle", **result.to_dict())
        return result

    except Exception as exc:
        try:
            await db.rollback()
        except Exception:
            pass
        result.error = str(exc)
        log.error("classifier.error", **result.to_dict(), exc_info=True)
        return result


async def run_classification_cycle(
    db: AsyncSession,
    gemini_client=None,
) -> list[ClassificationJobResult]:
    """Process up to settings.classification_batch_size pending raw_messages."""
    settings = get_settings()
    stmt = (
        select(RawMessage.id)
        .where(RawMessage.classification_status == ClassificationStatus.pending)
        .order_by(RawMessage.id)
        .limit(settings.classification_batch_size)
    )
    rows = await db.execute(stmt)
    ids = [r[0] for r in rows.all()]

    results: list[ClassificationJobResult] = []
    by_action: dict[str, int] = {}
    for rid in ids:
        r = await classify_message(rid, db, gemini_client=gemini_client)
        results.append(r)
        by_action[r.action] = by_action.get(r.action, 0) + 1

    log.info(
        "classifier.cycle_summary",
        batch_size=settings.classification_batch_size,
        processed=len(results),
        by_action=by_action,
    )
    return results
