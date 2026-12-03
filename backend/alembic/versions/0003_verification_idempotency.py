"""Persist verification idempotency results."""

from alembic import context, op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE idempotency_keys (
            id CHAR(36) NOT NULL,
            user_id CHAR(36) NOT NULL,
            operation VARCHAR(64) NOT NULL,
            `key` BINARY(32) NOT NULL,
            request_digest BINARY(32) NOT NULL,
            safe_result_reference CHAR(36) NOT NULL,
            expires_at DATETIME(6) NOT NULL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_idempotency_keys PRIMARY KEY (id),
            CONSTRAINT uq_idempotency_keys_actor_operation_key UNIQUE (user_id, operation, `key`),
            KEY ix_idempotency_keys_actor_operation_expiry (user_id, operation, expires_at),
            CONSTRAINT fk_idempotency_keys_user FOREIGN KEY (user_id) REFERENCES users (id)
                ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)


def downgrade() -> None:
    arguments = context.get_x_argument(as_dictionary=True)
    if arguments.get("target") != "test" or arguments.get("disposable") != "yes":
        raise SystemExit(
            "Revision 0003 downgrade requires -x target=test -x disposable=yes."
        )
    op.drop_table("idempotency_keys")
