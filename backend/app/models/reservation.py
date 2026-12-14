from datetime import datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME, INTEGER, TINYINT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.identity import EXACT_COLLATION, TABLE_OPTIONS, UpdatedRecord


class Reservation(UpdatedRecord, Base):
    __tablename__ = "reservations"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_reservations"),
        UniqueConstraint(
            "donation_id",
            "recipient_org_id",
            "active_slot",
            name="uq_reservations_active_slot",
        ),
        UniqueConstraint(
            "donation_id", "whole_slot", name="uq_reservations_whole_slot"
        ),
        Index(
            "ix_reservations_recipient_created", "recipient_org_id", "created_at", "id"
        ),
        Index("ix_reservations_expiry", "status", "expires_at", "id"),
        Index(
            "ix_reservations_donation_expiry",
            "donation_id",
            "status",
            "expires_at",
            "id",
        ),
        CheckConstraint("servings > 0", name="ck_reservations_servings"),
        CheckConstraint("expires_at > created_at", name="ck_reservations_window"),
        CheckConstraint(
            "(status = 'ACTIVE' AND ended_at IS NULL) OR "
            "(status IN ('CANCELLED', 'COMPLETED') AND ended_at IS NOT NULL AND ended_at >= created_at AND ended_at < expires_at) OR "
            "(status = 'EXPIRED' AND ended_at IS NOT NULL AND ended_at = expires_at)",
            name="ck_reservations_lifecycle",
        ),
        TABLE_OPTIONS,
    )

    donation_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "donations.id", name="fk_reservations_donation", ondelete="RESTRICT"
        ),
    )
    recipient_org_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey(
            "organisations.id", name="fk_reservations_recipient", ondelete="RESTRICT"
        ),
    )
    # Populated only for reservations made under the historical split model.
    servings: Mapped[int | None] = mapped_column(INTEGER())
    status: Mapped[str] = mapped_column(String(9, collation=EXACT_COLLATION))
    expires_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    ended_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    active_slot: Mapped[int | None] = mapped_column(
        TINYINT(),
        Computed("CASE WHEN status = 'ACTIVE' THEN 1 ELSE NULL END", persisted=False),
    )
    whole_slot: Mapped[int | None] = mapped_column(
        TINYINT(),
        Computed(
            "CASE WHEN servings IS NULL AND status IN ('ACTIVE', 'COMPLETED') THEN 1 ELSE NULL END",
            persisted=False,
        ),
    )
