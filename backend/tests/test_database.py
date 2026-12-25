import os

import pytest
from sqlalchemy import create_engine, text

from app.config import Settings
from app.database import create_database_engine, create_session_factory


def test_database_engine_connects_to_configured_postgres() -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run the PostgreSQL connectivity test.")

    engine = create_database_engine(Settings(_env_file=None, database_url=database_url))
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()


def test_sqlalchemy_engine_can_execute_query() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()


def test_session_factory_can_execute_query() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        session_factory = create_session_factory(engine)
        with session_factory() as session:
            assert session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()
