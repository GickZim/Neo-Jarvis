from collections.abc import Callable, Generator
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import BusinessWorkspace, User, UserSession
from app.services import auth, workspaces

SESSION_COOKIE = "jarvis_session"


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yield one database session for a request and always close it afterward."""
    with request.app.state.session_factory() as session:
        yield session


def current_session(request: Request, db: Session = Depends(get_db)) -> tuple[UserSession, User]:
    token = request.cookies.get(SESSION_COOKIE)
    found = auth.find_session(db, token) if token else None
    if found is None:
        raise ApiError(401, "unauthenticated", "Please log in.")
    return found


def current_user(found: tuple[UserSession, User] = Depends(current_session)) -> User:
    return found[1]


def require_permission(permission: str) -> Callable[..., BusinessWorkspace]:
    """Use on every route under /workspaces/{workspace_id}."""

    def dependency(
        workspace_id: UUID,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> BusinessWorkspace:
        return workspaces.require_access(
            db, user, workspace_id, permission, request.state.request_id
        )

    return dependency
