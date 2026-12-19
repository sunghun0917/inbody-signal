import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from psycopg import sql


@pytest.fixture(scope="session")
def test_engine():
    from app.cli import init_db
    from app.core.db import engine

    database = os.getenv("POSTGRES_TEST_DB", "inbody_test")
    if not database.endswith("_test") or len(database.encode("utf-8")) > 63 or database == engine.url.database:
        pytest.fail("개발 DB와 다른 _test 데이터베이스가 필요합니다.")

    admin = create_engine(
        engine.url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    isolated = create_engine(engine.url.set(database=database))
    name = sql.Identifier(database)
    try:
        with admin.connect() as conn:
            driver = conn.connection.driver_connection
            # 같은 테스트 DB를 쓰는 다른 실행의 DB를 지우지 않도록 세션 종료까지 잠근다.
            driver.execute("SELECT pg_advisory_lock(hashtext(%s))", (f"inbody:pytest:{database}",))
            driver.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(name))
            driver.execute(sql.SQL("CREATE DATABASE {}").format(name))
            try:
                init_db(isolated)
                yield isolated
            finally:
                isolated.dispose()
                driver.execute(sql.SQL("DROP DATABASE {}").format(name))
    finally:
        admin.dispose()


@pytest.fixture
def connection(test_engine):
    with test_engine.connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()
