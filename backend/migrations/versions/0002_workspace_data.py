"""Add workspace and business settings tables.

Revision ID: 0002_workspace_data
Revises: 0001_initial_baseline
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_workspace_data"
down_revision = "0001_initial_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "business_workspaces",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False, unique=True),
        sa.Column("business_type", sa.String(100), nullable=False),
        sa.Column("timezone", sa.String(100), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "business_settings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("business_workspaces.id"), nullable=False),
        sa.Column("setting_key", sa.String(150), nullable=False),
        sa.Column("setting_value", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.UniqueConstraint("workspace_id", "setting_key"),
    )
    op.create_index("ix_business_settings_workspace_id", "business_settings", ["workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_business_settings_workspace_id", table_name="business_settings")
    op.drop_table("business_settings")
    op.drop_table("business_workspaces")
