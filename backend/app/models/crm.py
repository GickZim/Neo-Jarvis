"""NeoTech CRM tables (Database Design Specification, migration 004). Every row has a workspace."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

Json = JSON().with_variant(JSONB(), "postgresql")


def _now() -> datetime:
    return datetime.now(UTC)


class PipelineStage(Base):
    __tablename__ = "pipeline_stages"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("business_workspaces.id"))
    name: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer)
    is_terminal: Mapped[bool] = mapped_column(Boolean, default=False)


class LeadSource(Base):
    __tablename__ = "lead_sources"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("business_workspaces.id"), index=True)
    source_type: Mapped[str] = mapped_column(String(50))
    source_name: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Prospect(Base):
    __tablename__ = "prospects"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="ck_prospects_status"),
        Index("ix_prospects_workspace_created", "workspace_id", "created_at"),
        Index("ix_prospects_workspace_domain", "workspace_id", "website_key"),
        Index("ix_prospects_workspace_name", "workspace_id", "name_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("business_workspaces.id"))
    company_name: Mapped[str] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(500))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    industry: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")
    assessment: Mapped[dict] = mapped_column(Json, default=dict)
    qualification_score: Mapped[int | None] = mapped_column(Integer)
    score_breakdown: Mapped[dict | None] = mapped_column(Json)
    # Normalised copies used only to spot duplicates.
    name_key: Mapped[str] = mapped_column(String(200))
    website_key: Mapped[str | None] = mapped_column(String(500))
    source_id: Mapped[UUID] = mapped_column(ForeignKey("lead_sources.id"))
    pipeline_stage_id: Mapped[UUID] = mapped_column(ForeignKey("pipeline_stages.id"))
    status: Mapped[str] = mapped_column(String(30), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class ProspectContact(Base):
    __tablename__ = "prospect_contacts"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    prospect_id: Mapped[UUID] = mapped_column(ForeignKey("prospects.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role_title: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    preferred_channel: Mapped[str | None] = mapped_column(String(30))
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")
    consent_status: Mapped[str] = mapped_column(String(30), default="unknown")


class LeadActivity(Base):
    __tablename__ = "lead_activities"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("business_workspaces.id"), index=True)
    prospect_id: Mapped[UUID] = mapped_column(ForeignKey("prospects.id"), index=True)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    activity_type: Mapped[str] = mapped_column(String(50))
    summary: Mapped[str] = mapped_column(String(1000))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    details: Mapped[dict] = mapped_column("metadata", Json, default=dict)
