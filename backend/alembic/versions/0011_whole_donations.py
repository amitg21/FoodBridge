"""Add whole-donation listings and exclusive reservations without rewriting history."""

from sqlalchemy import inspect

from alembic import context, op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode():
        inspector = inspect(op.get_bind())
        if any(
            any(column["name"] == field for column in inspector.get_columns(table))
            for table, field in (
                ("donations", "food_items"),
                ("reservations", "whole_slot"),
            )
        ):
            raise SystemExit("Review partial revision 0011 before retrying.")
    op.execute("""
        ALTER TABLE donations
            MODIFY food_name VARCHAR(160) NULL,
            MODIFY category VARCHAR(24) COLLATE utf8mb4_0900_bin NULL,
            MODIFY total_servings INT NULL,
            ADD COLUMN food_items JSON NULL,
            ADD CONSTRAINT ck_donations_content_mode CHECK (
                (food_items IS NULL AND food_name IS NOT NULL AND category IS NOT NULL
                 AND total_servings IS NOT NULL)
                OR (food_items IS NOT NULL AND listing_kind = 'SYNTHETIC'
                    AND food_name IS NULL AND category IS NULL AND total_servings IS NULL
                    AND reserved_servings = 0 AND completed_servings = 0
                    AND JSON_TYPE(food_items) = 'ARRAY'
                    AND JSON_LENGTH(food_items) BETWEEN 1 AND 10)
            )
        """)
    op.execute("""
        ALTER TABLE reservations
            MODIFY servings INT NULL,
            ADD COLUMN whole_slot TINYINT GENERATED ALWAYS AS (
                CASE WHEN servings IS NULL AND status IN ('ACTIVE', 'COMPLETED')
                     THEN 1 ELSE NULL END
            ) VIRTUAL,
            ADD CONSTRAINT uq_reservations_whole_slot UNIQUE (donation_id, whole_slot)
        """)


def downgrade() -> None:
    args = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or args.get("target") != "test"
        or args.get("disposable") != "yes"
    ):
        raise SystemExit(
            "Revision 0011 downgrade requires online -x target=test -x disposable=yes."
        )
    connection = op.get_bind()
    if (
        connection.exec_driver_sql(
            "SELECT 1 FROM donations WHERE food_items IS NOT NULL LIMIT 1"
        ).scalar()
        or connection.exec_driver_sql(
            "SELECT 1 FROM reservations WHERE servings IS NULL LIMIT 1"
        ).scalar()
    ):
        raise SystemExit(
            "Revision 0011 downgrade stopped because whole donations exist."
        )
    op.execute("""
        ALTER TABLE reservations
            DROP INDEX uq_reservations_whole_slot,
            DROP COLUMN whole_slot,
            MODIFY servings INT NOT NULL
        """)
    op.execute("""
        ALTER TABLE donations
            DROP CHECK ck_donations_content_mode,
            DROP COLUMN food_items,
            MODIFY food_name VARCHAR(160) NOT NULL,
            MODIFY category VARCHAR(24) COLLATE utf8mb4_0900_bin NOT NULL,
            MODIFY total_servings INT NOT NULL
        """)
