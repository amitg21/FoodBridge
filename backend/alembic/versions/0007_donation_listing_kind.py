"""Distinguish existing declared donations from synthetic listings."""

from alembic import context, op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE donations
        ADD COLUMN listing_kind VARCHAR(9) COLLATE utf8mb4_0900_bin
            NOT NULL DEFAULT 'DECLARED',
        ADD CONSTRAINT ck_donations_listing_kind CHECK (
            listing_kind IN ('DECLARED', 'SYNTHETIC')
            AND (listing_kind <> 'SYNTHETIC' OR preparation_at IS NULL)
        )
        """)


def downgrade() -> None:
    args = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or args.get("target") != "test"
        or args.get("disposable") != "yes"
    ):
        raise SystemExit(
            "Revision 0007 downgrade requires online -x target=test -x disposable=yes."
        )
    if (
        op.get_bind()
        .exec_driver_sql(
            "SELECT 1 FROM donations WHERE listing_kind = 'SYNTHETIC' LIMIT 1"
        )
        .scalar()
    ):
        raise SystemExit(
            "Revision 0007 downgrade stopped because synthetic listings exist."
        )
    op.execute("""
        ALTER TABLE donations
        DROP CHECK ck_donations_listing_kind,
        DROP COLUMN listing_kind
        """)
