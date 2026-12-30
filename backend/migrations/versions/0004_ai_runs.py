"""Add AI run trace tables and agent permissions.

Revision ID: 0004_ai_runs
Revises: 0003_identity_access
"""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_ai_runs"
down_revision = "0003_identity_access"
branch_labels = None
depends_on = None

PERMISSIONS = {"agent.run": "Start an AI task", "agent.read": "View AI task results"}
ROLE_NAMES = ("owner", "operator")

roles = sa.table("roles", sa.column("id", sa.Uuid()), sa.column("name", sa.String()))
permissions = sa.table(
    "permissions",
    sa.column("id", sa.Uuid()),
    sa.column("key", sa.String()),
    sa.column("description", sa.String()),
)
role_permissions = sa.table(
    "role_permissions", sa.column("role_id", sa.Uuid()), sa.column("permission_id", sa.Uuid())
)


def json_type():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def timestamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("business_workspaces.id"), nullable=False),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("agent_type", sa.String(50), nullable=False),
        sa.Column("model_provider", sa.String(100), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("result_text", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(100), nullable=True),
        timestamp("started_at"),
        timestamp("finished_at", nullable=True),
        sa.Column("token_usage", json_type(), nullable=False),
    )
    op.create_index("ix_agent_runs_workspace_started", "agent_runs", ["workspace_id", "started_at"])
    op.create_index("ix_agent_runs_requested_by", "agent_runs", ["requested_by"])
    op.create_table(
        "agent_steps",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("agent_run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id"), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("step_type", sa.String(30), nullable=False),
        sa.Column("summary", sa.String(500), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        timestamp("created_at"),
    )
    op.create_index("ix_agent_steps_agent_run_id", "agent_steps", ["agent_run_id"])
    op.create_table(
        "tool_executions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("business_workspaces.id"), nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id"), nullable=True),
        sa.Column("tool_name", sa.String(100), nullable=False),
        sa.Column("input_summary", sa.String(500), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        timestamp("started_at"),
        timestamp("finished_at", nullable=True),
        sa.Column("result_ref", json_type(), nullable=True),
    )
    op.create_index("ix_tool_executions_workspace_id", "tool_executions", ["workspace_id"])
    op.create_index("ix_tool_executions_agent_run_id", "tool_executions", ["agent_run_id"])

    connection = op.get_bind()
    ids = {key: uuid4() for key in PERMISSIONS}
    op.bulk_insert(
        permissions, [{"id": ids[k], "key": k, "description": d} for k, d in PERMISSIONS.items()]
    )
    role_ids = connection.execute(
        sa.select(roles.c.id).where(roles.c.name.in_(ROLE_NAMES))
    ).scalars().all()
    op.bulk_insert(
        role_permissions,
        [{"role_id": r, "permission_id": p} for r in role_ids for p in ids.values()],
    )


def downgrade() -> None:
    connection = op.get_bind()
    ids = connection.execute(
        sa.select(permissions.c.id).where(permissions.c.key.in_(tuple(PERMISSIONS)))
    ).scalars().all()
    connection.execute(sa.delete(role_permissions).where(role_permissions.c.permission_id.in_(ids)))
    connection.execute(sa.delete(permissions).where(permissions.c.id.in_(ids)))
    for table in ("tool_executions", "agent_steps", "agent_runs"):
        op.drop_table(table)
