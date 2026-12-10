-- Running upgrade 0007 -> 0008

ALTER TABLE donations ADD COLUMN pickup_snapshot JSON NULL,
        ADD CONSTRAINT ck_donations_pickup_snapshot CHECK (
            pickup_snapshot IS NULL OR
            (listing_kind = 'SYNTHETIC' AND JSON_TYPE(pickup_snapshot) = 'OBJECT')
        );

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
        ) ENGINE=InnoDB;

UPDATE alembic_version SET version_num='0008' WHERE alembic_version.version_num = '0007';
