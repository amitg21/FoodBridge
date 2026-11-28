"""Establish Alembic history before adding business tables."""

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Record the baseline revision without creating business tables."""


def downgrade() -> None:
    """Remove the baseline revision without dropping business tables."""
