"""Allow an explicitly unknown donation preparation time."""

from alembic import context, op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # MySQL rejects FALSE for a CHECK, while NULL comparisons evaluate to UNKNOWN.
    # The existing enforced time-window check continues to validate known times.
    op.execute("ALTER TABLE donations MODIFY COLUMN preparation_at DATETIME(6) NULL")


def downgrade() -> None:
    arguments = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or arguments.get("target") != "test"
        or arguments.get("disposable") != "yes"
    ):
        raise SystemExit(
            "Revision 0006 downgrade requires online -x target=test -x disposable=yes."
        )

    bind = op.get_bind()
    modes = set(
        bind.exec_driver_sql("SELECT @@SESSION.sql_mode").scalar_one().split(",")
    )
    if not modes & {"STRICT_TRANS_TABLES", "STRICT_ALL_TABLES"}:
        raise SystemExit("Revision 0006 downgrade requires strict SQL mode.")
    if bind.exec_driver_sql(
        "SELECT 1 FROM donations WHERE preparation_at IS NULL LIMIT 1"
    ).scalar():
        raise SystemExit(
            "Revision 0006 downgrade stopped because donations have unknown preparation times."
        )
    op.execute(
        "ALTER TABLE donations MODIFY COLUMN preparation_at DATETIME(6) NOT NULL"
    )
