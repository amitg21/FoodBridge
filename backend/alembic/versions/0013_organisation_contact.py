"""Store private organisation contact settings."""

import sqlalchemy as sa

from alembic import context, op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organisations", sa.Column("pickup_contact", sa.JSON(), nullable=True)
    )


def downgrade() -> None:
    args = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or args.get("target") != "test"
        or args.get("disposable") != "yes"
    ):
        raise SystemExit("Revision 0013 downgrade requires a disposable test schema.")
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT 1 FROM organisations WHERE pickup_contact IS NOT NULL LIMIT 1"
        )
        .scalar()
    ):
        raise SystemExit(
            "Revision 0013 downgrade stopped because contact settings exist."
        )
    op.drop_column("organisations", "pickup_contact")
