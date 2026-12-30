"""Add the CRM tables and permissions.

Revision ID: 0005_crm
Revises: 0004_ai_runs
"""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_crm"
down_revision = "0004_ai_runs"
branch_labels = None
depends_on = None

PERMISSIONS = {
    "prospect.read": "View prospects",
    "prospect.create": "Add prospects",
    "prospect.update": "Change prospects",
    "contact.create": "Add prospect contacts",
    "activity.create": "Record lead activity",
}
ROLE_KEYS = {
    "owner": tuple(PERMISSIONS),
    "operator": tuple(PERMISSIONS),
    "reviewer": ("prospect.read",),
    "read_only": ("prospect.read",),
}

roles = sa.table("roles", sa.column("id", sa.Uuid()), sa.column("name", sa.String()))
permissions = sa.table(
    "permissions", sa.column("id", sa.Uuid()), sa.column("key", sa.String()),
    sa.column("description", sa.String()),
)
role_permissions = sa.table(
    "role_permissions", sa.column("role_id", sa.Uuid()), sa.column("permission_id", sa.Uuid())
)


def pk():
    return sa.Column("id", sa.Uuid(), primary_key=True)


def ref(name, target, nullable=False):
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(target), nullable=nullable)


def text(name, length, nullable=False):
    return sa.Column(name, sa.String(length), nullable=nullable)


def time(name):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def json_column(name, nullable=False):
    return sa.Column(name, sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "pipeline_stages", pk(), ref("workspace_id", "business_workspaces.id"), text("name", 100),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_terminal", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("workspace_id", "name"),
    )
    op.create_table(
        "lead_sources", pk(), ref("workspace_id", "business_workspaces.id"),
        text("source_type", 50), text("source_name", 200), text("source_url", 500, True),
        time("discovered_at"),
    )
    op.create_index("ix_lead_sources_workspace_id", "lead_sources", ["workspace_id"])
    op.create_table(
        "prospects", pk(), ref("workspace_id", "business_workspaces.id"),
        text("company_name", 200), text("website", 500, True), text("email", 320, True),
        text("phone", 50, True), text("industry", 100, True), text("city", 100, True),
        text("country", 100, True), sa.Column("notes", sa.Text(), nullable=True),
        text("verification_status", 30), json_column("assessment"),
        sa.Column("qualification_score", sa.Integer(), nullable=True),
        json_column("score_breakdown", True), text("name_key", 200), text("website_key", 500, True),
        ref("source_id", "lead_sources.id"), ref("pipeline_stage_id", "pipeline_stages.id"),
        text("status", 30), time("created_at"), time("updated_at"),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_prospects_status"),
    )
    op.create_index("ix_prospects_workspace_created", "prospects", ["workspace_id", "created_at"])
    op.create_index("ix_prospects_workspace_domain", "prospects", ["workspace_id", "website_key"])
    op.create_index("ix_prospects_workspace_name", "prospects", ["workspace_id", "name_key"])
    op.create_table(
        "prospect_contacts", pk(), ref("prospect_id", "prospects.id"), text("full_name", 200),
        text("role_title", 200, True), text("email", 320, True), text("phone", 50, True),
        text("preferred_channel", 30, True), text("verification_status", 30),
        text("consent_status", 30),
    )
    op.create_index("ix_prospect_contacts_prospect_id", "prospect_contacts", ["prospect_id"])
    op.create_table(
        "lead_activities", pk(), ref("workspace_id", "business_workspaces.id"),
        ref("prospect_id", "prospects.id"), ref("actor_user_id", "users.id", True),
        text("activity_type", 50), text("summary", 1000), time("occurred_at"),
        json_column("metadata"),
    )
    op.create_index("ix_lead_activities_workspace_id", "lead_activities", ["workspace_id"])
    op.create_index("ix_lead_activities_prospect_id", "lead_activities", ["prospect_id"])

    ids = {key: uuid4() for key in PERMISSIONS}
    op.bulk_insert(
        permissions, [{"id": ids[k], "key": k, "description": d} for k, d in PERMISSIONS.items()]
    )
    found = op.get_bind().execute(sa.select(roles.c.id, roles.c.name)).all()
    op.bulk_insert(
        role_permissions,
        [
            {"role_id": role_id, "permission_id": ids[key]}
            for role_id, name in found
            for key in ROLE_KEYS.get(name, ())
        ],
    )


def downgrade() -> None:
    connection = op.get_bind()
    ids = connection.execute(
        sa.select(permissions.c.id).where(permissions.c.key.in_(tuple(PERMISSIONS)))
    ).scalars().all()
    connection.execute(sa.delete(role_permissions).where(role_permissions.c.permission_id.in_(ids)))
    connection.execute(sa.delete(permissions).where(permissions.c.id.in_(ids)))
    for table in (
        "lead_activities", "prospect_contacts", "prospects", "lead_sources", "pipeline_stages",
    ):
        op.drop_table(table)
