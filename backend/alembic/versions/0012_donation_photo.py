"""Add one optional photo to a donation."""

import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB

from alembic import context, op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("donations", sa.Column("photo_jpeg", MEDIUMBLOB(), nullable=True))


def downgrade() -> None:
    args = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or args.get("target") != "test"
        or args.get("disposable") != "yes"
    ):
        raise SystemExit("Revision 0012 downgrade requires a disposable test schema.")
    if (
        op.get_bind()
        .exec_driver_sql("SELECT 1 FROM donations WHERE photo_jpeg IS NOT NULL LIMIT 1")
        .scalar()
    ):
        raise SystemExit(
            "Revision 0012 downgrade stopped because donation photos exist."
        )
    op.drop_column("donations", "photo_jpeg")
