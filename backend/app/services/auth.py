from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import AuditEvent, User, UserSession
from app.security import hash_password, hash_token, new_session_token, verify_password
from app.services import audit

MAX_ATTEMPTS = 5
ATTEMPT_WINDOW = timedelta(minutes=15)


@lru_cache
def _dummy_hash() -> str:
    """Checked for unknown emails so response time does not reveal which accounts exist."""
    return hash_password("not-a-real-password")


def _check_rate_limit(db: Session, key: str, request_id: str) -> None:
    # Record the attempt before counting, so parallel guesses cannot all slip through.
    audit.record(
        db, actor_type="anonymous", actor_id=key, action="auth.login_attempt",
        entity_type="session", outcome="received", correlation_id=request_id,
    )
    db.commit()
    since = datetime.now(UTC) - ATTEMPT_WINDOW
    last_success = db.scalar(
        select(func.max(AuditEvent.occurred_at)).where(
            AuditEvent.actor_id == key, AuditEvent.action == "auth.login_success"
        )
    )
    query = select(func.count()).select_from(AuditEvent).where(
        AuditEvent.actor_id == key,
        AuditEvent.action == "auth.login_attempt",
        AuditEvent.occurred_at >= since,
    )
    if last_success is not None:
        query = query.where(AuditEvent.occurred_at > last_success)
    if db.scalar(query) > MAX_ATTEMPTS:
        raise ApiError(
            429, "rate_limited", "Too many login attempts. Try again later.",
            {"Retry-After": str(int(ATTEMPT_WINDOW.total_seconds()))},
        )


def login(
    db: Session, *, email: str, password: str, client_host: str, ttl: timedelta, request_id: str
) -> tuple[User, str]:
    key = f"{email}|{client_host}"
    _check_rate_limit(db, key, request_id)

    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(password, user.password_hash if user else _dummy_hash())
    if not user or not valid or user.status != "active":
        audit.record(
            db, actor_type="anonymous", actor_id=key, action="auth.login_failure",
            entity_type="session", outcome="failure", correlation_id=request_id,
        )
        db.commit()
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")

    token = new_session_token()
    session = UserSession(
        user_id=user.id, token_hash=hash_token(token), expires_at=datetime.now(UTC) + ttl
    )
    db.add(session)
    db.flush()
    audit.record(
        db, actor_id=key, action="auth.login_success", entity_type="session",
        entity_id=str(session.id), correlation_id=request_id, details={"user_id": str(user.id)},
    )
    db.commit()
    return user, token


def find_session(db: Session, token: str) -> tuple[UserSession, User] | None:
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
            User.status == "active",
        )
    ).first()
    return (row[0], row[1]) if row else None
