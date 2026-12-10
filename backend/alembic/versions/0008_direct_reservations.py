"""Add persistent direct reservations and a frozen pickup place."""

from sqlalchemy import inspect

from alembic import context, op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode():
        inspector = inspect(op.get_bind())
        if inspector.has_table("reservations") or any(
            column["name"] == "pickup_snapshot"
            for column in inspector.get_columns("donations")
        ):
            raise SystemExit(
                "Revision 0008 found existing reservation schema. Review partial MySQL DDL before retrying."
            )
    op.execute("""
        ALTER TABLE donations ADD COLUMN pickup_snapshot JSON NULL,
        ADD CONSTRAINT ck_donations_pickup_snapshot CHECK (
            pickup_snapshot IS NULL OR
            (listing_kind = 'SYNTHETIC' AND JSON_TYPE(pickup_snapshot) = 'OBJECT')
        )
        """)
    op.execute("""
        CREATE TABLE reservations (
            id CHAR(36) NOT NULL,
            donation_id CHAR(36) NOT NULL,
            recipient_org_id CHAR(36) NOT NULL,
            servings INT NOT NULL,
            status VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL,
            expires_at DATETIME(6) NOT NULL,
            ended_at DATETIME(6) NULL,
            active_slot TINYINT GENERATED ALWAYS AS (CASE WHEN status = 'ACTIVE' THEN 1 ELSE NULL END) VIRTUAL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_reservations PRIMARY KEY (id),
            CONSTRAINT uq_reservations_active_slot UNIQUE (donation_id, recipient_org_id, active_slot),
            KEY ix_reservations_recipient_created (recipient_org_id, created_at, id),
            KEY ix_reservations_expiry (status, expires_at, id),
            KEY ix_reservations_donation_expiry (donation_id, status, expires_at, id),
            CONSTRAINT fk_reservations_donation FOREIGN KEY (donation_id) REFERENCES donations (id) ON DELETE RESTRICT,
            CONSTRAINT fk_reservations_recipient FOREIGN KEY (recipient_org_id) REFERENCES organisations (id) ON DELETE RESTRICT,
            CONSTRAINT ck_reservations_servings CHECK (servings > 0),
            CONSTRAINT ck_reservations_window CHECK (expires_at > created_at),
            CONSTRAINT ck_reservations_status CHECK (
                (status = 'ACTIVE' AND ended_at IS NULL) OR
                (status = 'CANCELLED' AND ended_at IS NOT NULL AND ended_at >= created_at AND ended_at < expires_at) OR
                (status = 'EXPIRED' AND ended_at IS NOT NULL AND ended_at = expires_at)
            )
        ) ENGINE=InnoDB
        """)


def downgrade() -> None:
    args = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or args.get("target") != "test"
        or args.get("disposable") != "yes"
    ):
        raise SystemExit(
            "Revision 0008 downgrade requires online -x target=test -x disposable=yes."
        )
    connection = op.get_bind()
    if (
        connection.exec_driver_sql("SELECT 1 FROM reservations LIMIT 1").scalar()
        or connection.exec_driver_sql(
            "SELECT 1 FROM donations WHERE pickup_snapshot IS NOT NULL LIMIT 1"
        ).scalar()
    ):
        raise SystemExit(
            "Revision 0008 downgrade stopped because reservation history exists."
        )
    op.drop_table("reservations")
    op.execute(
        "ALTER TABLE donations DROP CHECK ck_donations_pickup_snapshot, DROP COLUMN pickup_snapshot"
    )
