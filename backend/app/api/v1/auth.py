from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.dependencies import SESSION_COOKIE, current_session, current_user, get_db
from app.models import User, UserSession
from app.schemas.identity import LoginRequest
from app.services import audit, auth, workspaces

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_data(user: User) -> dict:
    return {"id": str(user.id), "email": user.email, "display_name": user.display_name}


@router.post("/login")
def login(
    body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)
) -> dict:
    settings = request.app.state.settings
    ttl = timedelta(hours=settings.session_hours)
    user, token = auth.login(
        db,
        email=body.email,
        password=body.password,
        client_host=request.client.host if request.client else "unknown",
        ttl=ttl,
        request_id=request.state.request_id,
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(ttl.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.environment != "development",
        path="/",
    )
    return {"data": _user_data(user)}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    memberships = [
        {
            "workspace_id": str(workspace.id),
            "slug": workspace.slug,
            "role": role.name,
            "permissions": sorted(workspaces.permissions_for(db, role.id)),
        }
        for workspace, role in workspaces.list_for_user(db, user.id)
    ]
    return {"data": {**_user_data(user), "memberships": memberships}}


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    found: tuple[UserSession, User] = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    session, user = found
    session.revoked_at = datetime.now(UTC)
    audit.record(
        db, actor_id=str(user.id), action="auth.logout", entity_type="session",
        entity_id=str(session.id), correlation_id=request.state.request_id,
    )
    db.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response
