"""Add users, roles, permissions, memberships, sessions and audit events.

Revision ID: 0003_identity_access
Revises: 0002_workspace_data
"""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_identity_access"
down_revision = "0002_workspace_data"
branch_labels = None
depends_on = None

# Deliberately a frozen copy: old migrations must not change when app code changes.
ROLES = {
    "owner": ("Full control of a workspace", ("workspace.read", "workspace.manage")),
    "operator": ("Runs day-to-day operations", ("workspace.read",)),
    "reviewer": ("Reviews proposed work", ("workspace.read",)),
    "read_only": ("Can view only", ("workspace.read",)),
}
PERMISSIONS = {
    "workspace.read": "View a workspace and its settings",
    "workspace.manage": "Change a workspace and its settings",
}


def timestamp(name: str, **kwargs) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), **kwargs)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        timestamp("created_at", server_default=sa.func.now(), nullable=False),
        timestamp("updated_at", server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="ck_users_status"),
    )
    roles = op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False, unique=True),
        sa.Column("description", sa.String(255), nullable=False),
    )
    permissions = op.create_table(
        "permissions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.String(255), nullable=False),
    )
    role_permissions = op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Uuid(), sa.ForeignKey("roles.id"), primary_key=True),
        sa.Column("permission_id", sa.Uuid(), sa.ForeignKey("permissions.id"), primary_key=True),
    )
    op.create_table(
        "workspace_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("business_workspaces.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role_id", sa.Uuid(), sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.UniqueConstraint("workspace_id", "user_id"),
        sa.CheckConstraint("status IN ('active', 'revoked')", name="ck_memberships_status"),
    )
    op.create_index("ix_workspace_memberships_workspace_id", "workspace_memberships", ["workspace_id"])
    op.create_index("ix_workspace_memberships_user_id", "workspace_memberships", ["user_id"])
    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        timestamp("created_at", server_default=sa.func.now(), nullable=False),
        timestamp("expires_at", nullable=False),
        timestamp("revoked_at", nullable=True),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("business_workspaces.id"), nullable=True),
        sa.Column("actor_type", sa.String(30), nullable=False),
        sa.Column("actor_id", sa.String(400), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id", sa.String(100), nullable=True),
        sa.Column("outcome", sa.String(30), nullable=False),
        timestamp("occurred_at", nullable=False),
        sa.Column("correlation_id", sa.String(100), nullable=True),
        sa.Column("metadata", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
    )
    op.create_index("ix_audit_events_workspace_occurred", "audit_events", ["workspace_id", "occurred_at"])
    op.create_index("ix_audit_events_actor_action", "audit_events", ["actor_id", "action", "occurred_at"])

    permission_ids = {key: uuid4() for key in PERMISSIONS}
    role_ids = {name: uuid4() for name in ROLES}
    op.bulk_insert(
        permissions,
        [{"id": permission_ids[k], "key": k, "description": d} for k, d in PERMISSIONS.items()],
    )
    op.bulk_insert(
        roles,
        [{"id": role_ids[n], "name": n, "description": d} for n, (d, _) in ROLES.items()],
    )
    op.bulk_insert(
        role_permissions,
        [
            {"role_id": role_ids[n], "permission_id": permission_ids[k]}
            for n, (_, keys) in ROLES.items()
            for k in keys
        ],
    )


def downgrade() -> None:
    for table in (
        "audit_events",
        "user_sessions",
        "workspace_memberships",
        "role_permissions",
        "permissions",
        "roles",
        "users",
    ):
        op.drop_table(table)
