from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.dependencies import current_user, get_db, require_permission
from app.models import BusinessWorkspace, User
from app.schemas.identity import WorkspaceUpdate
from app.services import workspaces

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _workspace_data(workspace: BusinessWorkspace) -> dict:
    return {
        "id": str(workspace.id),
        "name": workspace.name,
        "slug": workspace.slug,
        "business_type": workspace.business_type,
        "timezone": workspace.timezone,
        "status": workspace.status,
        "created_at": workspace.created_at.isoformat(),
    }


@router.get("")
def list_workspaces(
    limit: int = Query(25, ge=1, le=100),
    cursor: str | None = Query(None, max_length=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = workspaces.list_for_user(db, user.id, limit=limit + 1, after=cursor)
    page, has_more = rows[:limit], len(rows) > limit
    return {
        "data": [_workspace_data(workspace) for workspace, _ in page],
        "pagination": {
            "next_cursor": page[-1][0].slug if has_more else None,
            "has_more": has_more,
            "limit": limit,
        },
    }


@router.get("/{workspace_id}")
def read_workspace(
    workspace: BusinessWorkspace = Depends(require_permission("workspace.read")),
    db: Session = Depends(get_db),
) -> dict:
    settings = workspaces.get_settings_map(db, workspace.id)
    return {"data": {**_workspace_data(workspace), "settings": settings}}


@router.patch("/{workspace_id}")
def update_workspace(
    body: WorkspaceUpdate,
    request: Request,
    workspace: BusinessWorkspace = Depends(require_permission("workspace.manage")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspaces.update(
        db,
        workspace,
        changes=body.model_dump(exclude_unset=True, exclude={"settings"}),
        settings=body.settings,
        actor_id=user.id,
        request_id=request.state.request_id,
    )
    settings = workspaces.get_settings_map(db, workspace.id)
    return {"data": {**_workspace_data(workspace), "settings": settings}}
