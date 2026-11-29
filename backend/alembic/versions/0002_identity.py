"""Create the six P1.1 identity tables with indexes in their CREATE statements."""

from alembic import context, op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Inline indexes let the migration accounts keep CREATE without a separate INDEX grant.
    op.execute("""
        CREATE TABLE users (
            id CHAR(36) NOT NULL,
            email_normalized VARCHAR(254) COLLATE utf8mb4_0900_bin NOT NULL,
            display_name VARCHAR(120) NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            role VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL,
            is_active TINYINT(1) NOT NULL DEFAULT 1,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_users PRIMARY KEY (id),
            CONSTRAINT uq_users_email_normalized UNIQUE (email_normalized),
            CONSTRAINT ck_users_role CHECK (role IN ('DONOR', 'RECIPIENT', 'COLLECTOR', 'ADMIN')),
            CONSTRAINT ck_users_is_active CHECK (is_active IN (0, 1))
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE organisations (
            id CHAR(36) NOT NULL,
            name VARCHAR(160) NOT NULL,
            type VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL,
            verification_status VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL DEFAULT 'PENDING',
            verified_by CHAR(36),
            verified_at DATETIME(6),
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_organisations PRIMARY KEY (id),
            CONSTRAINT ck_organisations_type CHECK (type IN ('DONOR', 'RECIPIENT')),
            CONSTRAINT ck_organisations_verification_status CHECK (
                verification_status IN ('PENDING', 'VERIFIED', 'REJECTED', 'SUSPENDED')
            ),
            KEY ix_organisations_verified_by (verified_by),
            CONSTRAINT fk_organisations_verified_by FOREIGN KEY (verified_by)
                REFERENCES users (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE organisation_members (
            id CHAR(36) NOT NULL,
            user_id CHAR(36) NOT NULL,
            organisation_id CHAR(36) NOT NULL,
            membership_role VARCHAR(6) COLLATE utf8mb4_0900_bin NOT NULL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_organisation_members PRIMARY KEY (id),
            CONSTRAINT uq_organisation_members_user_org UNIQUE (user_id, organisation_id),
            CONSTRAINT ck_organisation_members_role CHECK (membership_role IN ('OWNER', 'MEMBER')),
            KEY ix_organisation_members_organisation_id (organisation_id),
            CONSTRAINT fk_organisation_members_user FOREIGN KEY (user_id)
                REFERENCES users (id) ON DELETE RESTRICT,
            CONSTRAINT fk_organisation_members_org FOREIGN KEY (organisation_id)
                REFERENCES organisations (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE locations (
            id CHAR(36) NOT NULL,
            organisation_id CHAR(36) NOT NULL,
            label VARCHAR(120) NOT NULL,
            address_private VARCHAR(255) NOT NULL,
            latitude DECIMAL(9,6) NOT NULL,
            longitude DECIMAL(9,6) NOT NULL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_locations PRIMARY KEY (id),
            CONSTRAINT ck_locations_latitude CHECK (latitude BETWEEN -90 AND 90),
            CONSTRAINT ck_locations_longitude CHECK (longitude BETWEEN -180 AND 180),
            KEY ix_locations_organisation_id (organisation_id),
            CONSTRAINT fk_locations_org FOREIGN KEY (organisation_id)
                REFERENCES organisations (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE refresh_sessions (
            id CHAR(36) NOT NULL,
            user_id CHAR(36) NOT NULL,
            token_digest BINARY(32) NOT NULL,
            expires_at DATETIME(6) NOT NULL,
            revoked_at DATETIME(6),
            rotated_from CHAR(36),
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_refresh_sessions PRIMARY KEY (id),
            CONSTRAINT uq_refresh_sessions_token_digest UNIQUE (token_digest),
            CONSTRAINT uq_refresh_sessions_rotated_from UNIQUE (rotated_from),
            KEY ix_refresh_sessions_user_expires_at (user_id, expires_at),
            CONSTRAINT fk_refresh_sessions_user FOREIGN KEY (user_id)
                REFERENCES users (id) ON DELETE RESTRICT,
            CONSTRAINT fk_refresh_sessions_rotated_from FOREIGN KEY (rotated_from)
                REFERENCES refresh_sessions (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE audit_logs (
            id CHAR(36) NOT NULL,
            actor_user_id CHAR(36),
            action VARCHAR(64) NOT NULL,
            entity_type VARCHAR(64) NOT NULL,
            entity_id CHAR(36) NOT NULL,
            sanitized_metadata JSON NOT NULL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_audit_logs PRIMARY KEY (id),
            KEY ix_audit_logs_actor_user_id (actor_user_id),
            CONSTRAINT fk_audit_logs_actor FOREIGN KEY (actor_user_id)
                REFERENCES users (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)


def downgrade() -> None:
    arguments = context.get_x_argument(as_dictionary=True)
    if arguments.get("target") != "test" or arguments.get("disposable") != "yes":
        raise SystemExit(
            "Revision 0002 downgrade requires -x target=test -x disposable=yes."
        )
    for table in (
        "audit_logs",
        "refresh_sessions",
        "locations",
        "organisation_members",
        "organisations",
        "users",
    ):
        op.drop_table(table)
