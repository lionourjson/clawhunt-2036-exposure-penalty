"""Exposure accounting and penalty calculation.

CRM is represented by a small protocol-shaped data object; replace the adapter
with the S2-CRM client when that dependency is integrated.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.exposure import ExposureBucket


@dataclass(frozen=True)
class WeightVersion:
    """Effective matching weights relevant to this penalty."""
    exposure_window_days: int = 14
    exposure_top_n: int = 10
    exposure_free_allowance: int = 5
    exposure_penalty_per_match: int = 2
    exposure_penalty_cap: int = 20

    def __post_init__(self) -> None:
        if self.exposure_window_days < 1 or self.exposure_top_n < 1:
            raise ValueError("window and top_n must be positive")
        if min(self.exposure_free_allowance, self.exposure_penalty_per_match,
               self.exposure_penalty_cap) < 0:
            raise ValueError("penalty settings must be non-negative")


@dataclass(frozen=True)
class CompanyProfile:
    company_id: str
    joined_on: date
    employee_band: str


@dataclass
class MatchResult:
    company_id: str
    score: float = 100.0
    penalties: list[dict[str, Any]] = field(default_factory=list)


def record_recommendation_exposures(
    session: Session,
    *,
    org_id: str,
    site_id: str,
    recommendation_id: str,
    ranked_company_ids: list[str],
    weights: WeightVersion,
    today: date | None = None,
) -> int:
    """Record each eligible company once for a recommendation, within top N."""
    if not org_id or not site_id or not recommendation_id:
        raise ValueError("org_id, site_id and recommendation_id are required")
    if len(ranked_company_ids) != len(set(ranked_company_ids)):
        raise ValueError("ranked company ids must be unique")
    bucket_date = today or datetime.now(timezone.utc).date()
    ids = ranked_company_ids[: weights.exposure_top_n]
    if not ids:
        return 0
    stmt = insert(ExposureBucket).values([
        {
            "org_id": org_id,
            "site_id": site_id,
            "company_id": company_id,
            "recommendation_id": recommendation_id,
            "bucket_date": bucket_date,
            "exposure_count": 1,
        }
        for company_id in ids
    ]).on_conflict_do_nothing(
        constraint="uq_exposure_org_site_company_recommendation"
    ).returning(ExposureBucket.id)
    return len(session.execute(stmt).scalars().all())


def count_recent_exposures(
    session: Session,
    *,
    org_id: str,
    site_id: str,
    company_id: str,
    weights: WeightVersion,
    today: date | None = None,
) -> int:
    """Sum daily buckets in the configured inclusive calendar-day window."""
    end = today or datetime.now(timezone.utc).date()
    start = end - timedelta(days=weights.exposure_window_days - 1)
    stmt = select(func.coalesce(func.sum(ExposureBucket.exposure_count), 0)).where(
        ExposureBucket.org_id == org_id,
        ExposureBucket.site_id == site_id,
        ExposureBucket.company_id == company_id,
        ExposureBucket.bucket_date >= start,
        ExposureBucket.bucket_date <= end,
        ExposureBucket.deleted_at.is_(None),
    )
    return int(session.scalar(stmt) or 0)


def calculate_exposure_penalty(
    exposure_count: int,
    profile: CompanyProfile,
    weights: WeightVersion,
    *,
    today: date | None = None,
) -> dict[str, Any] | None:
    """Return the penalty entry or None if no points are deducted."""
    if exposure_count < 0:
        raise ValueError("exposure_count must be non-negative")
    current = today or datetime.now(timezone.utc).date()
    if profile.joined_on > current:
        raise ValueError("joined_on cannot be in the future")
    new_member = (current - profile.joined_on).days < 90
    small_business = profile.employee_band.strip().casefold() == "small"
    allowance = weights.exposure_free_allowance + (3 if new_member or small_business else 0)
    points = min(
        weights.exposure_penalty_cap,
        weights.exposure_penalty_per_match * max(0, exposure_count - allowance),
    )
    if points == 0:
        return None
    return {
        "code": "exposure_frequency",
        "points": points,
        "exposure_count": exposure_count,
        "reason": f"近 {weights.exposure_window_days} 天已被推荐 {exposure_count} 次，扣 {points} 分",
    }


def apply_exposure_penalty(
    result: MatchResult,
    exposure_count: int,
    profile: CompanyProfile,
    weights: WeightVersion,
    *,
    today: date | None = None,
) -> MatchResult:
    penalty = calculate_exposure_penalty(exposure_count, profile, weights, today=today)
    if penalty is not None:
        result.penalties.append(penalty)
        result.score -= penalty["points"]
    return result
