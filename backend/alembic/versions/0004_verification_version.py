"""Add a per-organisation verification version."""

import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from alembic import context, op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organisations",
        sa.Column(
            "verification_version",
            mysql.INTEGER(unsigned=True),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )


def downgrade() -> None:
    arguments = context.get_x_argument(as_dictionary=True)
    if arguments.get("target") != "test" or arguments.get("disposable") != "yes":
        raise SystemExit(
            "Revision 0004 downgrade requires -x target=test -x disposable=yes."
        )
    op.drop_column("organisations", "verification_version")
