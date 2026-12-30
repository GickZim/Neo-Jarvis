"""Import models so their tables are registered with Alembic metadata."""

from app.models.ai import AgentRun, AgentStep, ToolExecution
from app.models.audit import AuditEvent
from app.models.crm import (
    LeadActivity,
    LeadSource,
    PipelineStage,
    Prospect,
    ProspectContact,
)
from app.models.identity import (
    Permission,
    Role,
    RolePermission,
    User,
    UserSession,
    WorkspaceMembership,
)
from app.models.workspace import BusinessSetting, BusinessWorkspace

__all__ = [
    "LeadActivity",
    "LeadSource",
    "PipelineStage",
    "Prospect",
    "ProspectContact",
    "AgentRun",
    "AgentStep",
    "ToolExecution",
    "AuditEvent",
    "BusinessSetting",
    "BusinessWorkspace",
    "Permission",
    "Role",
    "RolePermission",
    "User",
    "UserSession",
    "WorkspaceMembership",
]
