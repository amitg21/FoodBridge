from datetime import datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Computed,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import BINARY, DATETIME, INTEGER, TINYINT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.identity import EXACT_COLLATION, TABLE_OPTIONS, IdentityRecord


class ReservationOtpIssuance(IdentityRecord, Base):
    __tablename__ = "reservation_otp_issuances"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_reservation_otp_issuances"),
        UniqueConstraint("reservation_id", "id", name="uq_pickup_otp_issue_target"),
        UniqueConstraint(
            "reservation_id", "current_slot", name="uq_pickup_otp_current"
        ),
        UniqueConstraint("reservation_id", "repeat_tag", name="uq_pickup_otp_repeat"),
        Index("ix_pickup_otp_issued", "reservation_id", "created_at", "id"),
        Index("ix_pickup_otp_issuer", "issuer_user_id"),
        CheckConstraint("expires_at > created_at", name="ck_pickup_otp_window"),
        CheckConstraint(
            "(consumed_at IS NULL OR (invalidated_at IS NULL AND "
            "consumed_at >= created_at AND consumed_at < expires_at)) AND "
            "(invalidated_at IS NULL OR invalidated_at >= created_at)",
            name="ck_pickup_otp_terminal",
        ),
        TABLE_OPTIONS,
    )

    reservation_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "reservations.id", name="fk_pickup_otp_reservation", ondelete="RESTRICT"
        ),
    )
    issuer_user_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("users.id", name="fk_pickup_otp_issuer", ondelete="RESTRICT"),
    )
    donor_version: Mapped[int] = mapped_column(INTEGER(unsigned=True))
    recipient_version: Mapped[int] = mapped_column(INTEGER(unsigned=True))
    code_digest: Mapped[bytes] = mapped_column(BINARY(32))
    repeat_tag: Mapped[bytes] = mapped_column(BINARY(32))
    expires_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    consumed_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    invalidated_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    current_slot: Mapped[int | None] = mapped_column(
        TINYINT(),
        Computed(
            "CASE WHEN consumed_at IS NULL AND invalidated_at IS NULL THEN 1 ELSE NULL END",
            persisted=False,
        ),
    )


class ReservationOtpAttempt(IdentityRecord, Base):
    __tablename__ = "reservation_otp_attempts"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_reservation_otp_attempts"),
        ForeignKeyConstraint(
            ["reservation_id", "issuance_id"],
            [
                "reservation_otp_issuances.reservation_id",
                "reservation_otp_issuances.id",
            ],
            name="fk_pickup_otp_attempt_issue",
            ondelete="RESTRICT",
        ),
        Index("ix_pickup_otp_attempt_issue", "reservation_id", "issuance_id"),
        Index("ix_pickup_otp_failed", "reservation_id", "outcome", "created_at", "id"),
        Index("ix_pickup_otp_verifier", "verifier_user_id"),
        UniqueConstraint("audit_event_id", name="uq_pickup_otp_completion_audit"),
        CheckConstraint(
            "(outcome = 'MISMATCH' AND audit_event_id IS NULL) OR "
            "(outcome = 'COMPLETED' AND audit_event_id IS NOT NULL)",
            name="ck_pickup_otp_attempt_outcome",
        ),
        TABLE_OPTIONS,
    )

    reservation_id: Mapped[str] = mapped_column(CHAR(36))
    issuance_id: Mapped[str] = mapped_column(CHAR(36))
    verifier_user_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("users.id", name="fk_pickup_otp_verifier", ondelete="RESTRICT"),
    )
    outcome: Mapped[str] = mapped_column(String(9, collation=EXACT_COLLATION))
    audit_event_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey(
            "audit_logs.id", name="fk_pickup_otp_completion_audit", ondelete="RESTRICT"
        ),
    )
