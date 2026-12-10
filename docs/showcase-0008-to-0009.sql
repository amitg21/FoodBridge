-- Running upgrade 0008 -> 0009

ALTER TABLE reservations DROP CHECK ck_reservations_status,
        ADD CONSTRAINT ck_reservations_lifecycle CHECK (
            (status = 'ACTIVE' AND ended_at IS NULL) OR
            (status IN ('CANCELLED', 'COMPLETED') AND ended_at IS NOT NULL AND ended_at >= created_at AND ended_at < expires_at) OR
            (status = 'EXPIRED' AND ended_at IS NOT NULL AND ended_at = expires_at)
        );

CREATE TABLE reservation_otp_issuances (
            reservation_id CHAR(36) NOT NULL,
            issuer_user_id CHAR(36) NOT NULL,
            donor_version INT UNSIGNED NOT NULL,
            recipient_version INT UNSIGNED NOT NULL,
            code_digest BINARY(32) NOT NULL,
            repeat_tag BINARY(32) NOT NULL,
            expires_at DATETIME(6) NOT NULL,
            consumed_at DATETIME(6) NULL,
            invalidated_at DATETIME(6) NULL,
            current_slot TINYINT GENERATED ALWAYS AS (CASE WHEN consumed_at IS NULL AND invalidated_at IS NULL THEN 1 ELSE NULL END) VIRTUAL,
            id CHAR(36) NOT NULL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_reservation_otp_issuances PRIMARY KEY (id),
            CONSTRAINT uq_pickup_otp_issue_target UNIQUE (reservation_id, id),
            CONSTRAINT uq_pickup_otp_current UNIQUE (reservation_id, current_slot),
            CONSTRAINT uq_pickup_otp_repeat UNIQUE (reservation_id, repeat_tag),
            KEY ix_pickup_otp_issued (reservation_id, created_at, id),
            KEY ix_pickup_otp_issuer (issuer_user_id),
            CONSTRAINT ck_pickup_otp_window CHECK (expires_at > created_at),
            CONSTRAINT ck_pickup_otp_terminal CHECK (
                (consumed_at IS NULL OR (invalidated_at IS NULL AND consumed_at >= created_at AND consumed_at < expires_at)) AND
                (invalidated_at IS NULL OR invalidated_at >= created_at)
            ),
            CONSTRAINT fk_pickup_otp_reservation FOREIGN KEY (reservation_id) REFERENCES reservations (id) ON DELETE RESTRICT,
            CONSTRAINT fk_pickup_otp_issuer FOREIGN KEY (issuer_user_id) REFERENCES users (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB;

CREATE TABLE reservation_otp_attempts (
            reservation_id CHAR(36) NOT NULL,
            issuance_id CHAR(36) NOT NULL,
            verifier_user_id CHAR(36) NOT NULL,
            outcome VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL,
            audit_event_id CHAR(36) NULL,
            id CHAR(36) NOT NULL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_reservation_otp_attempts PRIMARY KEY (id),
            CONSTRAINT uq_pickup_otp_completion_audit UNIQUE (audit_event_id),
            KEY ix_pickup_otp_attempt_issue (reservation_id, issuance_id),
            KEY ix_pickup_otp_failed (reservation_id, outcome, created_at, id),
            KEY ix_pickup_otp_verifier (verifier_user_id),
            CONSTRAINT ck_pickup_otp_attempt_outcome CHECK (
                (outcome = 'MISMATCH' AND audit_event_id IS NULL) OR
                (outcome = 'COMPLETED' AND audit_event_id IS NOT NULL)
            ),
            CONSTRAINT fk_pickup_otp_attempt_issue FOREIGN KEY (reservation_id, issuance_id)
                REFERENCES reservation_otp_issuances (reservation_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_pickup_otp_verifier FOREIGN KEY (verifier_user_id) REFERENCES users (id) ON DELETE RESTRICT,
            CONSTRAINT fk_pickup_otp_completion_audit FOREIGN KEY (audit_event_id) REFERENCES audit_logs (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB;

UPDATE alembic_version SET version_num='0009' WHERE alembic_version.version_num = '0008';
