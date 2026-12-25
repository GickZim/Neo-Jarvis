"""Establish a migration baseline before business schema is introduced.

Revision ID: 0001_initial_baseline
Revises:
"""

revision = "0001_initial_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Milestone 2 starts the identity and workspace schema per the API roadmap.
    pass


def downgrade() -> None:
    pass
