from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth_security import AuthError
from app.core.database import Database
from app.models import AuditLog, Donation, Reservation, ReservationOtpIssuance
from app.services.supply_demand import stamp_update

EXPIRY_BATCH_SIZE = 25


def reservation_unavailable() -> AuthError:
    return AuthError(503, "DEPENDENCY_UNAVAILABLE", "Pickup service is unavailable.")


def reservation_event(
    session: Session,
    row: Reservation,
    action: str,
    now: datetime,
    actor_id: str | None = None,
) -> AuditLog:
    event = AuditLog(
        actor_user_id=actor_id,
        action=action,
        entity_type="reservation",
        entity_id=row.id,
        sanitized_metadata={
            "organisation_id": row.recipient_org_id,
            "donation_id": row.donation_id,
        },
        created_at=now,
    )
    session.add(event)
    return event


def release_pickups(donation: Donation, legacy_servings: int, now: datetime) -> None:
    if donation.reserved_servings < legacy_servings:
        raise reservation_unavailable()
    donation.reserved_servings -= legacy_servings
    stamp_update(donation, now)


def outstanding_issuance(
    session: Session, reservation_id: str
) -> ReservationOtpIssuance | None:
    # The caller holds the reservation lock.
    return session.scalar(
        select(ReservationOtpIssuance)
        .where(
            ReservationOtpIssuance.reservation_id == reservation_id,
            ReservationOtpIssuance.current_slot == 1,
        )
        .with_for_update()
    )


def invalidate_issuance(session: Session, reservation_id: str, now: datetime) -> None:
    issuance = outstanding_issuance(session, reservation_id)
    if issuance is not None:
        issuance.invalidated_at = now


def sweep_expired(database: Database, now: datetime) -> int:
    # Discover one candidate, then lock the donation before re-reading its due rows.
    with database.sessions.begin() as session:
        session.connection(execution_options={"isolation_level": "READ COMMITTED"})
        due = (Reservation.status == "ACTIVE", Reservation.expires_at <= now)
        target = session.scalar(
            select(Reservation.donation_id)
            .where(*due)
            .order_by(Reservation.expires_at, Reservation.id)
            .limit(1)
        )
        if target is None:
            return 0
        donation = session.get(Donation, target, with_for_update=True)
        if (
            donation is None
            or donation.listing_kind != "SYNTHETIC"
            or donation.collection_deadline > now
        ):
            raise reservation_unavailable()
        rows = session.scalars(
            select(Reservation)
            .where(Reservation.donation_id == target, *due)
            .order_by(Reservation.expires_at, Reservation.id)
            .limit(EXPIRY_BATCH_SIZE)
            .with_for_update()
        ).all()
        if not rows:
            return 0
        release_pickups(donation, sum(row.servings or 0 for row in rows), now)
        for row in rows:
            invalidate_issuance(session, row.id, now)
            row.status = "EXPIRED"
            row.ended_at = row.expires_at
            stamp_update(row, now)
            reservation_event(session, row, "RESERVATION_EXPIRED", now)
        return len(rows)
