from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from json import dumps
from uuid import UUID

from sqlalchemy import and_, func, not_, select
from sqlalchemy.orm import Session, aliased, undefer

from app.core.auth_security import AuthError, utc_now
from app.core.database import Database
from app.models import (
    AuditLog,
    Donation,
    FoodSafetyRecord,
    GeoFixtureSite,
    IdempotencyKey,
    Location,
    Organisation,
    PickupGeoSnapshot,
    Reservation,
)
from app.schemas.geography import GeoPoint, PickupDirections
from app.schemas.reservations import (
    PickupPlace,
    ReservationCancelled,
    ReservationCreated,
    ReservationDetail,
    ReservationFilters,
    ReservationPage,
    ReservationSummary,
    ReserveFood,
)
from app.services.donations import membership_for
from app.services.geography_places import matches_fixture
from app.services.organisations import active_actor, forbidden, not_found
from app.services.reservation_expiry import (
    invalidate_issuance,
    release_servings,
    reservation_event,
    reservation_unavailable,
    sweep_expired,
)
from app.services.supply_demand import (
    REPLAY_WINDOW,
    as_utc,
    key_conflict,
    remember,
    saved_key,
    stamp_update,
)

CREATE = "reservation.create"
CANCEL = "reservation.cancel"


def conflict(code: str, message: str) -> AuthError:
    return AuthError(409, code, message)


def reserve_state_conflict() -> AuthError:
    return conflict(
        "RESERVATION_STATE_CONFLICT",
        "This pickup is no longer available for that action.",
    )


def require_verified(organisation: Organisation) -> None:
    if organisation.verification_status != "VERIFIED":
        raise conflict(
            "ORGANISATION_STATE_CONFLICT",
            "The recipient organisation must be verified.",
        )


def require_scope(
    session: Session,
    actor_id: str,
    role: str,
    *,
    lock: bool = False,
    owner: bool = False,
) -> str:
    actor = active_actor(session, actor_id, lock=lock)
    if actor.role != role:
        raise forbidden()
    membership = membership_for(session, actor_id, lock=lock)
    if membership is None or (owner and membership.membership_role != "OWNER"):
        raise forbidden()
    return membership.organisation_id


def scoped_pickup_donation(session: Session, org_id: str, pickup_id: str) -> str:
    target = session.scalar(
        select(Reservation.donation_id).where(
            Reservation.id == pickup_id, Reservation.recipient_org_id == org_id
        )
    )
    if target is None:
        raise not_found()
    return target


def scoped_donor_pickup(
    session: Session, org_id: str, pickup_id: str, donation_id: str | None = None
) -> tuple[str, str]:
    query = (
        select(Reservation.donation_id, Reservation.recipient_org_id)
        .join(Donation, Donation.id == Reservation.donation_id)
        .where(
            Reservation.id == pickup_id,
            Donation.donor_org_id == org_id,
            Donation.listing_kind == "SYNTHETIC",
        )
    )
    if donation_id is not None:
        query = query.where(Reservation.donation_id == donation_id)
    result = session.execute(query).tuples().one_or_none()
    if result is None:
        raise not_found()
    return result


def pickup_row(
    session: Session, pickup_id: str, org_id: str, donation_id: str
) -> Reservation:
    row = session.get(Reservation, pickup_id, with_for_update=True)
    if row is None or row.recipient_org_id != org_id or row.donation_id != donation_id:
        raise not_found()
    return row


def lock_target(
    session: Session, target: str, recipient_id: str, *, lock_place: bool = False
) -> tuple[Donation, Organisation, Organisation, Location | None]:
    probe = session.execute(
        select(Donation.donor_org_id, Donation.location_id).where(
            Donation.id == target, Donation.listing_kind == "SYNTHETIC"
        )
    ).one_or_none()
    if probe is None:
        raise not_found()
    donor_id, location_id = probe
    # The existing donor write path locks its organisation, then locations, then the donation.
    organisations = {
        org_id: session.get(Organisation, org_id, with_for_update=True)
        for org_id in sorted({recipient_id, donor_id})
    }
    recipient, donor = organisations[recipient_id], organisations[donor_id]
    if (
        recipient is None
        or recipient.type != "RECIPIENT"
        or donor is None
        or donor.type != "DONOR"
    ):
        raise not_found()
    location = (
        session.get(Location, location_id, with_for_update=True) if lock_place else None
    )
    donation = session.get(
        Donation,
        target,
        options=(undefer(Donation.pickup_snapshot),),
        with_for_update=True,
    )
    if (
        donation is None
        or donation.listing_kind != "SYNTHETIC"
        or donation.donor_org_id != donor.id
    ):
        raise not_found()
    if lock_place and (
        location is None
        or location.organisation_id != donor.id
        or donation.location_id != location.id
    ):
        raise reserve_state_conflict()
    return donation, recipient, donor, location


def fingerprint(org_id: str, target: str, servings: int | None = None) -> bytes:
    return sha256(
        dumps([org_id, target, servings], separators=(",", ":")).encode()
    ).digest()


def replay(
    session: Session,
    saved: IdempotencyKey,
    digest: bytes,
    actor_id: str,
    org_id: str,
    donation_id: str,
    action: str,
) -> AuditLog:
    if saved.request_digest != digest:
        raise key_conflict()
    event = session.get(AuditLog, saved.safe_result_reference)
    if (
        event is None
        or event.actor_user_id != actor_id
        or event.action != action
        or event.entity_type != "reservation"
        or event.sanitized_metadata
        != {
            "organisation_id": org_id,
            "donation_id": donation_id,
        }
    ):
        raise reservation_unavailable()
    return event


def summary(
    row: Reservation, food_name: str, name: str, now: datetime
) -> ReservationSummary:
    elapsed = row.status == "ACTIVE" and row.expires_at <= now
    ended = row.expires_at if elapsed else row.ended_at
    return ReservationSummary(
        id=row.id,
        donation_id=row.donation_id,
        food_name=food_name,
        organisation_name=name,
        servings=row.servings,
        status="EXPIRED" if elapsed else row.status,
        expires_at=as_utc(row.expires_at),
        created_at=as_utc(row.created_at),
        ended_at=as_utc(ended) if ended else None,
    )


class ReservationService:
    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = utc_now,
        *,
        demo_mode: bool = False,
    ):
        self.database = database
        self.clock = clock
        self.demo_mode = demo_mode

    def _now(self) -> datetime:
        return as_utc(self.clock()).replace(tzinfo=None)

    def _require_demo(self) -> None:
        if not self.demo_mode:
            raise not_found()

    def create(
        self, actor_id: str, data: ReserveFood, key: str
    ) -> tuple[ReservationCreated, bool]:
        self._require_demo()
        with self.database.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            org_id = require_scope(
                session, actor_id, "RECIPIENT", lock=True, owner=True
            )
            target = str(data.donation_id)
            donation, recipient, donor, location = lock_target(
                session, target, org_id, lock_place=True
            )
            require_verified(recipient)
            if donor.verification_status != "VERIFIED":
                raise not_found()
            now = self._now()
            key_digest = sha256(key.encode("ascii")).digest()
            digest = fingerprint(org_id, target, data.servings)
            saved = saved_key(session, actor_id, CREATE, key_digest)
            if saved is not None and saved.expires_at > now:
                event = replay(
                    session,
                    saved,
                    digest,
                    actor_id,
                    org_id,
                    target,
                    "RESERVATION_CREATED",
                )
                pickup_row(session, event.entity_id, org_id, target)
                return ReservationCreated(
                    id=event.entity_id, created_at=as_utc(event.created_at)
                ), True
            if donation.lifecycle != "OPEN" or donation.collection_deadline <= now:
                raise reserve_state_conflict()
            if (
                session.scalar(
                    select(FoodSafetyRecord.id)
                    .where(FoodSafetyRecord.donation_id == target)
                    .with_for_update()
                )
                is not None
            ):
                raise not_found()
            if (
                session.scalar(
                    select(Reservation.id)
                    .where(
                        Reservation.donation_id == target,
                        Reservation.recipient_org_id == org_id,
                        Reservation.active_slot == 1,
                    )
                    .with_for_update()
                )
                is not None
            ):
                raise conflict(
                    "ACTIVE_RESERVATION_CONFLICT",
                    "Your organisation already has an active pickup for this donation.",
                )
            if (
                data.servings
                > donation.total_servings
                - donation.reserved_servings
                - donation.completed_servings
            ):
                raise conflict(
                    "RESERVATION_QUANTITY_CONFLICT",
                    "There are fewer servings available. Refresh the listing.",
                )
            if donation.pickup_snapshot is None:
                if (
                    donation.reserved_servings
                    or donation.completed_servings
                    or location is None
                ):
                    raise reserve_state_conflict()
                donation.pickup_snapshot = PickupPlace(
                    label=location.label, address=location.address_private
                ).model_dump()
                if location.geo_fixture_site_id is not None:
                    site = session.get(GeoFixtureSite, location.geo_fixture_site_id)
                    if site is not None and matches_fixture(location, site):
                        session.add(
                            PickupGeoSnapshot(
                                donation_id=target,
                                area_id=site.area_id,
                                latitude=site.latitude,
                                longitude=site.longitude,
                                guidance=site.guidance,
                                allow_handoff=site.allow_handoff,
                            )
                        )
            row = Reservation(
                donation_id=target,
                recipient_org_id=org_id,
                servings=data.servings,
                status="ACTIVE",
                expires_at=donation.collection_deadline,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            donation.reserved_servings += row.servings
            stamp_update(donation, now)
            session.flush()
            event = reservation_event(
                session, row, "RESERVATION_CREATED", now, actor_id
            )
            retention = min(REPLAY_WINDOW, datetime.max - row.expires_at)
            remember(
                session,
                saved,
                actor_id,
                CREATE,
                key_digest,
                digest,
                event,
                now,
                retain_until=row.expires_at + retention,
            )
            return ReservationCreated(id=row.id, created_at=as_utc(now)), False

    def cancel(
        self, actor_id: str, pickup_id: UUID, key: str
    ) -> tuple[ReservationCancelled, bool]:
        self._require_demo()
        with self.database.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            org_id = require_scope(
                session, actor_id, "RECIPIENT", lock=True, owner=True
            )
            target = str(pickup_id)
            donation_id = scoped_pickup_donation(session, org_id, target)
            donation, recipient, _, _ = lock_target(session, donation_id, org_id)
            require_verified(recipient)
            row = pickup_row(session, target, org_id, donation.id)
            now = self._now()
            key_digest = sha256(key.encode("ascii")).digest()
            digest = fingerprint(org_id, target)
            saved = saved_key(session, actor_id, CANCEL, key_digest)
            if saved is not None and saved.expires_at > now:
                event = replay(
                    session,
                    saved,
                    digest,
                    actor_id,
                    org_id,
                    donation_id,
                    "RESERVATION_CANCELLED",
                )
                if (
                    event.entity_id != target
                    or row.ended_at != event.created_at
                    or row.status != "CANCELLED"
                ):
                    raise reservation_unavailable()
                return ReservationCancelled(
                    id=target, cancelled_at=as_utc(event.created_at)
                ), True
            if row.status != "ACTIVE" or not row.created_at <= now < row.expires_at:
                raise reserve_state_conflict()
            release_servings(donation, row.servings, now)
            invalidate_issuance(session, row.id, now)
            row.status = "CANCELLED"
            row.ended_at = now
            stamp_update(row, now)
            event = reservation_event(
                session, row, "RESERVATION_CANCELLED", now, actor_id
            )
            remember(session, saved, actor_id, CANCEL, key_digest, digest, event, now)
            return ReservationCancelled(id=target, cancelled_at=as_utc(now)), False

    def get(self, actor_id: str, pickup_id: UUID) -> ReservationDetail:
        self._require_demo()
        with self.database.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            org_id = require_scope(session, actor_id, "RECIPIENT", lock=True)
            target = str(pickup_id)
            donation_id = scoped_pickup_donation(session, org_id, target)
            donation, recipient, donor, _ = lock_target(session, donation_id, org_id)
            row = pickup_row(session, target, org_id, donation_id)
            item = summary(row, donation.food_name, donor.name, self._now())
            reveal = (
                item.status == "ACTIVE"
                and donation.lifecycle == "OPEN"
                and recipient.verification_status
                == donor.verification_status
                == "VERIFIED"
            )
            return ReservationDetail(
                **item.model_dump(), pickup=donation.pickup_snapshot if reveal else None
            )

    def directions(self, actor_id: str, pickup_id: UUID) -> PickupDirections:
        self._require_demo()
        with self.database.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            org_id = require_scope(session, actor_id, "RECIPIENT", lock=True)
            target = str(pickup_id)
            donation_id = scoped_pickup_donation(session, org_id, target)
            donation, recipient, donor, _ = lock_target(session, donation_id, org_id)
            row = pickup_row(session, target, org_id, donation_id)
            if not (
                row.status == "ACTIVE"
                and row.expires_at > self._now()
                and donation.lifecycle == "OPEN"
                and donation.pickup_snapshot is not None
                and recipient.verification_status
                == donor.verification_status
                == "VERIFIED"
            ):
                raise not_found()
            snapshot = session.get(PickupGeoSnapshot, donation_id)
            if snapshot is None:
                return PickupDirections(
                    guidance="Use the address in your confirmed pickup details."
                )
            return PickupDirections(
                guidance=snapshot.guidance,
                destination=GeoPoint(
                    latitude=float(snapshot.latitude),
                    longitude=float(snapshot.longitude),
                )
                if snapshot.allow_handoff
                else None,
            )

    def list(
        self,
        actor_id: str,
        filters: ReservationFilters,
        donation_id: UUID | None = None,
    ) -> ReservationPage:
        self._require_demo()
        with self.database.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            org_id = require_scope(
                session, actor_id, "DONOR" if donation_id else "RECIPIENT"
            )
            organisation = session.get(Organisation, org_id)
            if organisation is None or organisation.type != (
                "DONOR" if donation_id else "RECIPIENT"
            ):
                raise forbidden()
            if donation_id is not None:
                donor_scope = (
                    Donation.id == str(donation_id),
                    Donation.donor_org_id == org_id,
                    Donation.listing_kind == "SYNTHETIC",
                )
                if session.scalar(select(Donation.id).where(*donor_scope)) is None:
                    raise not_found()
                scope = donor_scope
                other_id = Reservation.recipient_org_id
            else:
                scope = (Reservation.recipient_org_id == org_id,)
                other_id = Donation.donor_org_id
            now = self._now()
            other = aliased(Organisation)
            active = and_(Reservation.status == "ACTIVE", Reservation.expires_at > now)
            query = (
                select(Reservation, Donation.food_name, other.name)
                .join(Donation, Donation.id == Reservation.donation_id)
                .join(other, other.id == other_id)
                .where(*scope, active if filters.view == "active" else not_(active))
            )
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.execute(
                query.order_by(Reservation.created_at.desc(), Reservation.id.desc())
                .limit(filters.limit)
                .offset(filters.offset)
            ).all()
            page = ReservationPage(
                items=[summary(row, food, name, now) for row, food, name in rows],
                total=total,
                limit=filters.limit,
                offset=filters.offset,
            )
        # Keep housekeeping outside the scoped read and independent of verification.
        sweep_expired(self.database, now)
        return page

    def donor_detail(
        self, actor_id: str, donation_id: UUID, pickup_id: UUID
    ) -> ReservationSummary:
        self._require_demo()
        with self.database.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            org_id = require_scope(session, actor_id, "DONOR", lock=True)
            target, recipient_id = scoped_donor_pickup(
                session, org_id, str(pickup_id), str(donation_id)
            )
            donation, recipient, donor, _ = lock_target(session, target, recipient_id)
            if donor.id != org_id:
                raise not_found()
            row = pickup_row(session, str(pickup_id), recipient_id, target)
            return summary(row, donation.food_name, recipient.name, self._now())
