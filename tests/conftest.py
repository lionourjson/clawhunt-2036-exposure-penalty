"""PostgreSQL test fixture; connection URLs are supplied by environment."""
import os
from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.models.base import Base
from app.models.exposure import ExposureBucket  # noqa: F401


_SERVER_INFO: list[str] = []


def pytest_terminal_summary(terminalreporter) -> None:
    """Show which server the integration tests really talked to (no credentials)."""
    terminalreporter.section("database used by integration tests")
    for line in _SERVER_INFO or ["none: integration tests did not connect"]:
        terminalreporter.write_line(line)


def _ensure_database(admin_url: str, test_url: str) -> None:
    target = make_url(test_url)
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    quoted_name = admin.dialect.identifier_preparer.quote_identifier(target.database)
    with admin.connect() as connection:
        exists = connection.execute(
            text("select 1 from pg_database where datname = :dbname"),
            {"dbname": target.database},
        ).scalar()
        if not exists:
            connection.exec_driver_sql(f"CREATE DATABASE {quoted_name}")
    admin.dispose()


@pytest.fixture(scope="session")
def pg_engine() -> Generator[Engine, None, None]:
    test_url = os.environ.get("APP_DATABASE_TEST_URL")
    admin_url = os.environ.get("APP_DATABASE_ADMIN_URL")
    if not test_url or not admin_url:
        pytest.skip(
            "PostgreSQL integration tests require APP_DATABASE_TEST_URL and "
            "APP_DATABASE_ADMIN_URL"
        )
    _ensure_database(admin_url, test_url)
    engine = create_engine(test_url, future=True)
    Base.metadata.create_all(engine)
    with engine.connect() as connection:
        version, database, port = connection.execute(
            text("select version(), current_database(), inet_server_port()")
        ).one()
    _SERVER_INFO.append(
        f"dialect={engine.dialect.name} driver={engine.dialect.driver} "
        f"database={database} port={port}\n{version}"
    )
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(pg_engine: Engine) -> Generator[Session, None, None]:
    connection = pg_engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection, autoflush=False, expire_on_commit=False)()
    yield session
    session.close()
    transaction.rollback()
    connection.close()
