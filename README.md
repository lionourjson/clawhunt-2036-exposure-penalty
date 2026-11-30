# Exposure frequency matching penalty

A PostgreSQL 16 component for recording daily recommendation exposures and applying a configurable match penalty. All enterprise and demand identifiers in tests and reports are fictional.

## Requirements and configuration

Python 3.11+, PostgreSQL 16, and the packages in `requirements.txt` are required. Database URLs are read from environment variables; no credential is stored in the repository.

Set `APP_DATABASE_URL` to the application PostgreSQL URL before starting the service. Set `APP_DATABASE_TEST_URL` to an isolated PostgreSQL test database and `APP_DATABASE_ADMIN_URL` to a PostgreSQL administrator database URL before running integration tests. The test fixture creates the isolated database when it is missing. The same `APP_DATABASE_URL` is used by Alembic. No credentials are supplied as source-code defaults.

## Database migration

Run `alembic upgrade head` after setting `APP_DATABASE_URL`. The `match_exposure_buckets` table is indexed by tenant, company, and date. Its unique tenant/company/recommendation key makes repeated ranking writes idempotent.

## Test and simulation

Run the full suite with `python -m pytest -v --tb=short`. Tests use PostgreSQL through `APP_DATABASE_TEST_URL` and isolate data with a transaction per test. The concurrent idempotence test uses two independent database sessions.

Latest verification output (Python 3.14.3, pytest 9.2.0, PostgreSQL 16):

```text
============================= 13 passed in 0.26s =============================
```

Run `python scripts/simulate_leaderboard.py`. It generates `reports/leaderboard_simulation.md` from 30 fictional demands with eight candidates each and asserts that the largest share of all top-five placements is no more than 40%. The observed maximum share was 13.3% (20 of 150 top-five placements).

## S2-CRM integration point

`CompanyProfile` is the S2-CRM adapter boundary and accepts a company identifier, join date, and employee-size band. Replace the adapter with the CRM client when S2-CRM is integrated. The matching caller supplies the effective `WeightVersion` and persists ranking exposures with `record_recommendation_exposures` in its transaction. This repository does not implement the recommendation ranking algorithm or CRM core objects.

## Behavior and boundaries

The window includes the current UTC date and the preceding `window_days - 1` days. Only candidates within the configured top N are recorded. Penalty parameters come from the effective `WeightVersion`. Existing members receive five free exposures; a member with tenure under 90 days or a small business receives three extra free exposures. The cap and per-exposure points are configurable. Penalties are appended to `MatchResult.penalties` with a readable reason.

Invalid window and penalty settings, negative exposure counts, future join dates, missing tenant identifiers, and duplicate candidate identifiers are rejected. Duplicate writes for the same tenant/company/recommendation are idempotent. Tenant identifiers are part of every aggregate query.
