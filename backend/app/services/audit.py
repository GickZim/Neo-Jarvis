from uuid import UUID

from sqlalchemy.orm import Session

from app.models import AuditEvent


def record(
    db: Session,
    *,
    actor_id: str,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    outcome: str = "success",
    workspace_id: UUID | None = None,
    actor_type: str = "user",
    correlation_id: str | None = None,
    details: dict | None = None,
) -> None:
    """Add an audit event to the current transaction. The caller commits."""
    db.add(
        AuditEvent(
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            outcome=outcome,
            workspace_id=workspace_id,
            correlation_id=correlation_id,
            details=details or {},
        )
    )
