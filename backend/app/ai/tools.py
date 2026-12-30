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
from app.services import workspaces


class NoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActivityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=10, ge=1, le=20, description="How many events to return")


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
    )
}
