"""Registry of the only operations a model may ask for.

A handler receives the workspace from the authenticated request, never from the model.
To add a tool: write an input model and a handler, then register it.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, BusinessWorkspace
from app.services import crm, workspaces


class NoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActivityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=10, ge=1, le=20, description="How many events to return")


class ProspectSearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name_contains: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    min_score: int | None = Field(default=None, ge=0, le=100)
    limit: int = Field(default=10, ge=1, le=20)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    permission: str
    handler: Callable[[Session, BusinessWorkspace, BaseModel], dict]
    requires_approval: bool = False

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_model.model_json_schema(),
            },
        }


def _business_profile(db: Session, workspace: BusinessWorkspace, _: BaseModel) -> dict:
    return {
        "name": workspace.name,
        "slug": workspace.slug,
        "business_type": workspace.business_type,
        "timezone": workspace.timezone,
        "status": workspace.status,
        "settings": workspaces.get_settings_map(db, workspace.id),
    }


def _recent_activity(db: Session, workspace: BusinessWorkspace, args: ActivityInput) -> dict:
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.workspace_id == workspace.id)
        .order_by(AuditEvent.occurred_at.desc())
        .limit(args.limit)
    )
    return {
        "events": [
            {"action": e.action, "outcome": e.outcome, "occurred_at": e.occurred_at.isoformat()}
            for e in events
        ]
    }


def _search_prospects(db: Session, workspace: BusinessWorkspace, args: ProspectSearchInput) -> dict:
    rows = crm.search(
        db, workspace.id, query=args.name_contains, city=args.city,
        min_score=args.min_score, limit=args.limit + 1,
    )
    names = {s.id: s.name for s in crm.stages(db, workspace.id)}
    # Company facts only: emails, phone numbers and contacts are not sent to the AI provider.
    return {
        "prospects": [
            {
                "company_name": p.company_name,
                "industry": p.industry,
                "city": p.city,
                "website": p.website,
                "score": p.qualification_score,
                "stage": names[p.pipeline_stage_id],
                "verification_status": p.verification_status,
            }
            for p in rows[: args.limit]
        ],
        "more_available": len(rows) > args.limit,
    }


REGISTRY: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool(
            name="get_business_profile",
            description="Get the saved profile and settings of the current business.",
            input_model=NoInput,
            permission="workspace.read",
            handler=_business_profile,
        ),
        Tool(
            name="get_recent_activity",
            description="List recent recorded actions in the current business, newest first.",
            input_model=ActivityInput,
            permission="workspace.read",
            handler=_recent_activity,
        ),
        Tool(
            name="search_prospects",
            description="Search this business's saved sales prospects, newest first.",
            input_model=ProspectSearchInput,
            permission="prospect.read",
            handler=_search_prospects,
        ),
    )
}
