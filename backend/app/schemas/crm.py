from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Verification = Literal["unverified", "verified"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _web_url(value: str | None) -> str | None:
    if value and not value.lower().startswith(("http://", "https://")):
        raise ValueError("Must start with http:// or https://")
    return value or None


class Source(Strict):
    """Where the details came from. Required, so nothing in the CRM is of unknown origin."""

    type: Literal["website", "directory", "social", "referral", "in_person", "other"]
    name: str = Field(min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=500)

    _url = field_validator("url")(_web_url)


class Assessment(Strict):
    """Your judgement on each SRS scoring criterion. Contact details are checked automatically."""

    website_status: Literal["none", "poor", "adequate", "unknown"] = "unknown"
    clear_business_activity: bool = False
    potential_digital_needs: bool = False
    business_relevance: bool = False
    commercial_opportunity: bool = False


class ProspectFields(Strict):
    website: str | None = Field(default=None, max_length=500)
    email: str | None = Field(default=None, max_length=320, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=50)
    industry: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=4000)

    _url = field_validator("website")(_web_url)


class ProspectCreate(ProspectFields):
    company_name: str = Field(min_length=1, max_length=200)
    source: Source
    verification_status: Verification = "unverified"
    assessment: Assessment = Field(default_factory=Assessment)
    allow_duplicate: bool = False


class ProspectUpdate(ProspectFields):
    company_name: str | None = Field(default=None, min_length=1, max_length=200)
    verification_status: Verification | None = None
    assessment: Assessment | None = None
    status: Literal["active", "archived"] | None = None

    @model_validator(mode="after")
    def required_fields_not_null(self) -> "ProspectUpdate":
        for name in ("company_name", "verification_status", "assessment", "status"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null.")
        return self


class StageChange(Strict):
    stage_id: UUID


class ContactCreate(Strict):
    full_name: str = Field(min_length=1, max_length=200)
    role_title: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=320, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=50)
    preferred_channel: Literal["email", "phone", "whatsapp", "instagram"] | None = None
    verification_status: Verification = "unverified"
    consent_status: Literal["unknown", "given", "refused"] = "unknown"


class ActivityCreate(Strict):
    activity_type: Literal["research", "call", "email", "meeting", "reply", "follow_up", "note"]
    summary: str = Field(min_length=1, max_length=1000)
