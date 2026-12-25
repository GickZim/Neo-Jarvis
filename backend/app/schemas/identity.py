import re
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.security import MAX_PASSWORD_LENGTH

SECRET_LIKE = re.compile(
    r"password|passwd|secret|token|api[_-]?key|private[_-]?key|credential|service[_-]?role", re.I
)


def _reject_secret_keys(value: object) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if SECRET_LIKE.search(str(key)):
                raise ValueError("Secrets must not be stored in workspace settings.")
            _reject_secret_keys(item)
    elif isinstance(value, list):
        for item in value:
            _reject_secret_keys(item)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        return value.strip().lower()


class WorkspaceUpdate(BaseModel):
    """Only these fields can change. slug and status are deliberately not editable."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    business_type: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str | None = Field(default=None, max_length=100)
    settings: dict[str, dict] = Field(default_factory=dict, max_length=20)

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str | None) -> str | None:
        if value is not None and value not in available_timezones():
            raise ValueError("Unknown timezone, for example use Africa/Harare.")
        return value

    @field_validator("settings")
    @classmethod
    def safe_settings(cls, value: dict[str, dict]) -> dict[str, dict]:
        if any(not key or len(key) > 150 for key in value):
            raise ValueError("Setting names must be 1 to 150 characters.")
        _reject_secret_keys(value)
        if len(str(value)) > 20_000:
            raise ValueError("Settings are too large.")
        return value

    @model_validator(mode="after")
    def no_explicit_nulls(self) -> "WorkspaceUpdate":
        for field in ("name", "business_type", "timezone"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self
