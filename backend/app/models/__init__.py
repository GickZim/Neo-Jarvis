"""Import models so their tables are registered with Alembic metadata."""

from app.models.audit import AuditEvent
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
