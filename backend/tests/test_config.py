from app.config import Settings


def test_settings_accept_environment_values() -> None:
    settings = Settings(
        _env_file=None,
        app_name="Test API",
        environment="test",
        database_url="postgresql+psycopg://test:test@localhost/test_db",
    )
    assert settings.app_name == "Test API"
    assert settings.environment == "test"
    assert settings.database_url.startswith("postgresql+psycopg://")
