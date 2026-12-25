from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import (
    BusinessSetting,
    BusinessWorkspace,
    Permission,
    Role,
    RolePermission,
    User,
    WorkspaceMembership,
)
from app.services import audit


def _member_workspaces(user_id: UUID):
    """Every workspace query starts here, so nothing can skip the membership check."""
    return (
        select(BusinessWorkspace, Role)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == BusinessWorkspace.id)
        .join(Role, Role.id == WorkspaceMembership.role_id)
        .where(
            WorkspaceMembership.user_id == user_id,
            WorkspaceMembership.status == "active",
            BusinessWorkspace.status == "active",
        )
        .order_by(BusinessWorkspace.slug)
    )


def permissions_for(db: Session, role_id: UUID) -> set[str]:
    return set(
        db.scalars(
            select(Permission.key)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
        )
    )


def list_for_user(
    db: Session, user_id: UUID, *, limit: int | None = None, after: str | None = None
) -> list[tuple[BusinessWorkspace, Role]]:
    """Workspaces the user may read, ordered by slug."""
    query = _member_workspaces(user_id).where(
        Role.id.in_(
            select(RolePermission.role_id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(Permission.key == "workspace.read")
        )
    )
    if after:
        query = query.where(BusinessWorkspace.slug > after)
    if limit:
        query = query.limit(limit)
    return [(workspace, role) for workspace, role in db.execute(query)]


def require_access(
    db: Session, user: User, workspace_id: UUID, permission: str, request_id: str
) -> BusinessWorkspace:
    row = db.execute(
        _member_workspaces(user.id).where(BusinessWorkspace.id == workspace_id)
    ).first()
    if row is None:
        # Same answer for "does not exist" and "not yours", so nothing leaks.
        raise ApiError(404, "not_found", "Workspace not found.")
    workspace, role = row
    if permission not in permissions_for(db, role.id):
        audit.record(
            db, actor_id=str(user.id), action="access.denied", entity_type="workspace",
            entity_id=str(workspace.id), workspace_id=workspace.id, outcome="denied",
            correlation_id=request_id, details={"permission": permission},
        )
        db.commit()
        raise ApiError(403, "permission_denied", "You do not have permission to perform this action.")
    return workspace


def get_settings_map(db: Session, workspace_id: UUID) -> dict[str, dict]:
    rows = db.scalars(select(BusinessSetting).where(BusinessSetting.workspace_id == workspace_id))
    return {row.setting_key: row.setting_value for row in rows}


def update(
    db: Session,
    workspace: BusinessWorkspace,
    *,
    changes: dict,
    settings: dict[str, dict],
    actor_id: UUID,
    request_id: str,
) -> None:
    for field, value in changes.items():
        setattr(workspace, field, value)
    existing = {
        row.setting_key: row
        for row in db.scalars(
            select(BusinessSetting).where(BusinessSetting.workspace_id == workspace.id)
        )
    }
    for key, value in settings.items():
        if key in existing:
            existing[key].setting_value = value
        else:
            db.add(BusinessSetting(workspace_id=workspace.id, setting_key=key, setting_value=value))
    # Log which fields changed, not their contents.
    audit.record(
        db, actor_id=str(actor_id), action="workspace.updated", entity_type="workspace",
        entity_id=str(workspace.id), workspace_id=workspace.id, correlation_id=request_id,
        details={"fields": sorted(changes), "settings": sorted(settings)},
    )
    db.commit()
