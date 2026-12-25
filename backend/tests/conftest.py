import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client():
    settings = Settings(database_url="sqlite+pysqlite:///:memory:")
    app = create_app(settings, engine_factory=lambda _: create_engine(settings.database_url))
    with TestClient(app) as test_client:
        yield test_client
