from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "NEO JARVIS API"
    environment: str = "development"
    session_hours: int = Field(default=12, ge=1, le=168)
    allowed_origins: list[str] = ["http://localhost:3000"]
    database_url: str = Field(
        default="postgresql+psycopg://neo_jarvis:change-me@localhost:5432/neo_jarvis",
        min_length=1,
    )
