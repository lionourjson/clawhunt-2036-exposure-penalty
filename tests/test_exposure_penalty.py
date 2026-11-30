from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from uuid import uuid4

import pytest

from app.matching.exposure import (
    CompanyProfile,
    MatchResult,
    WeightVersion,
    apply_exposure_penalty,
    calculate_exposure_penalty,
    count_recent_exposures,
    record_recommendation_exposures,
)
from app.models.exposure import ExposureBucket
from scripts.simulate_leaderboard import simulate
from sqlalchemy import delete
from sqlalchemy.orm import Session

TODAY = date(2026, 11, 30)
STANDARD = CompanyProfile("co-established", TODAY - timedelta(days=180), "medium")
WEIGHTS = WeightVersion()


@pytest.mark.parametrize(("count", "expected"), [(5, 0), (6, 2), (20, 20)])
def test_penalty_formula(count, expected):
    actual = calculate_exposure_penalty(count, STANDARD, WEIGHTS, today=TODAY)
    assert (actual["points"] if actual else 0) == expected


def test_new_member_and_small_company_get_three_extra_free_exposures():
    new = CompanyProfile("co-new", TODAY - timedelta(days=89), "medium")
    small = CompanyProfile("co-small", TODAY - timedelta(days=180), "small")
    both = CompanyProfile("co-both", TODAY - timedelta(days=89), "small")
    for profile in (new, small, both):
        assert calculate_exposure_penalty(8, profile, WEIGHTS, today=TODAY) is None
        assert calculate_exposure_penalty(9, profile, WEIGHTS, today=TODAY)["points"] == 2


def test_ninety_day_boundary_is_not_new_member():
    profile = CompanyProfile("co-boundary", TODAY - timedelta(days=90), "medium")
    assert calculate_exposure_penalty(6, profile, WEIGHTS, today=TODAY)["points"] == 2


def test_penalty_is_written_to_match_penalties_with_readable_reason():
    result = apply_exposure_penalty(MatchResult("co-established"), 9, STANDARD, WEIGHTS, today=TODAY)
    assert result.score == 92
    assert result.penalties[0] == {
        "code": "exposure_frequency",
        "points": 8,
        "exposure_count": 9,
        "reason": "近 14 天已被推荐 9 次，扣 8 分",
    }


def test_daily_buckets_top_n_and_idempotence(db_session):
    ids = [f"co-{i}" for i in range(12)]
    assert record_recommendation_exposures(
        db_session, org_id="org-test", site_id="site-test", recommendation_id="rec-1",
        ranked_company_ids=ids, weights=WeightVersion(exposure_top_n=10), today=TODAY,
    ) == 10
    db_session.flush()
    assert record_recommendation_exposures(
        db_session, org_id="org-test", site_id="site-test", recommendation_id="rec-1",
        ranked_company_ids=ids, weights=WeightVersion(exposure_top_n=10), today=TODAY,
    ) == 0
    db_session.flush()
    assert db_session.query(ExposureBucket).count() == 10
    assert count_recent_exposures(
        db_session, org_id="org-test", site_id="site-test", company_id="co-0",
        weights=WEIGHTS, today=TODAY,
    ) == 1
    assert db_session.query(ExposureBucket).filter_by(company_id="co-10").count() == 0


def test_concurrent_duplicate_recommendation_write_is_idempotent(pg_engine):
    recommendation_id = f"rec-{uuid4()}"

    def write_once():
        with Session(pg_engine) as session:
            inserted = record_recommendation_exposures(
                session, org_id="org-test", site_id="site-test",
                recommendation_id=recommendation_id, ranked_company_ids=["co-race"],
                weights=WEIGHTS, today=TODAY,
            )
            session.commit()
            return inserted

    with ThreadPoolExecutor(max_workers=2) as pool:
        inserted = list(pool.map(lambda _: write_once(), range(2)))
    assert sorted(inserted) == [0, 1]
    with Session(pg_engine) as session:
        session.execute(delete(ExposureBucket).where(
            ExposureBucket.recommendation_id == recommendation_id
        ))
        session.commit()


def test_window_includes_cutoff_day_and_excludes_older_bucket(db_session):
    db_session.add_all([
        ExposureBucket(org_id="org-test", site_id="site-test", company_id="co-x",
                       recommendation_id="rec-inside", bucket_date=TODAY - timedelta(days=13), exposure_count=2),
        ExposureBucket(org_id="org-test", site_id="site-test", company_id="co-x",
                       recommendation_id="rec-today", bucket_date=TODAY, exposure_count=3),
        ExposureBucket(org_id="org-test", site_id="site-test", company_id="co-x",
                       recommendation_id="rec-outside", bucket_date=TODAY - timedelta(days=14), exposure_count=7),
    ])
    db_session.flush()
    assert count_recent_exposures(
        db_session, org_id="org-test", site_id="site-test", company_id="co-x",
        weights=WEIGHTS, today=TODAY,
    ) == 5


def test_tenant_isolation(db_session):
    db_session.add(ExposureBucket(
        org_id="org-other", site_id="site-test", company_id="co-x",
        recommendation_id="rec-other", bucket_date=TODAY, exposure_count=11,
    ))
    db_session.flush()
    assert count_recent_exposures(
        db_session, org_id="org-test", site_id="site-test", company_id="co-x",
        weights=WEIGHTS, today=TODAY,
    ) == 0


def test_thirty_demand_simulation_keeps_any_company_below_forty_percent():
    appearances, demand_count = simulate()
    assert demand_count == 30
    assert len(appearances) == 8
    assert max(appearances.values()) / (demand_count * 5) <= 0.40


def test_invalid_settings_and_inputs_are_rejected():
    with pytest.raises(ValueError):
        WeightVersion(exposure_window_days=0)
    with pytest.raises(ValueError):
        calculate_exposure_penalty(-1, STANDARD, WEIGHTS, today=TODAY)
    future = CompanyProfile("co-future", TODAY + timedelta(days=1), "medium")
    with pytest.raises(ValueError):
        calculate_exposure_penalty(1, future, WEIGHTS, today=TODAY)


def test_duplicate_company_ids_rejected_before_top_n_slice(db_session):
    with pytest.raises(ValueError, match="unique"):
        record_recommendation_exposures(
            db_session, org_id="org-test", site_id="site-test", recommendation_id="rec-dup",
            ranked_company_ids=["co-1", "co-1"], weights=WEIGHTS, today=TODAY,
        )
