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
    GeoArea,
    GeoFixtureSite,
    IdempotencyKey,
    Location,
    Organisation,
    PickupGeoSnapshot,
    Reservation,
)
from app.schemas.donations import DiscoveryFilters
from app.schemas.geography import REAL_GEOGRAPHY_ID, GeoPoint, PickupDirections
from app.schemas.reservations import (
    PartnerReservationDetail,
    PickupPlace,
    ReservationCancelled,
    ReservationCreated,
    ReservationDetail,
    ReservationFilters,
    ReservationPage,
    ReservationSummary,
    ReserveFood,
)
from app.services.donations import DonationService, food_items, membership_for
from app.services.geography_places import (
    PIN_GUIDANCE,
    REAL_PIN_GUIDANCE,
    REAL_PIN_PREFIX,
    matches_fixture,
)
from app.services.organisations import (
    DONOR_ACTIVE_STATUSES,
    active_actor,
    forbidden,
    not_found,
)
from app.services.reservation_expiry import (
    invalidate_issuance,
    release_pickups,
    reservation_event,
    reservation_unavailable,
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


def require_discoverable_pickup(
    session: Session,
    database: Database,
    actor_id: str,
    donation: Donation,
    location: Location | None,
    data: ReserveFood,
    now: datetime,
    allow_legacy: bool,
) -> None:
    snapshot = (
        session.get(PickupGeoSnapshot, donation.id)
        if donation.pickup_snapshot is not None
        else None
    )
    site = (
        session.get(GeoFixtureSite, location.geo_fixture_site_id)
        if location is not None and location.geo_fixture_site_id is not None
        else None
    )
    area_id = snapshot.area_id if snapshot else site.area_id if site else None
    if area_id is None or (snapshot is None and not matches_fixture(location, site)):
        raise not_found()
    area = session.get(GeoArea, area_id)
    if area is None:
        raise not_found()
    is_real = (
        area.city_id == REAL_GEOGRAPHY_ID
        or (snapshot is not None and snapshot.guidance == REAL_PIN_GUIDANCE)
        or (site is not None and site.id.startswith(REAL_PIN_PREFIX))
    )
    if not is_real and not allow_legacy:
        raise not_found()
    filters = (
        DiscoveryFilters(city_id=REAL_GEOGRAPHY_ID, radius_km=data.radius_km)
        if is_real
        else DiscoveryFilters(city_id=area.city_id, mode="same_city")
    )
    service = DonationService(database, clock=lambda: as_utc(now), demo_mode=True)
    try:
        query = service.discovery_query(session, actor_id, filters)
    except AuthError as error:
        if error.code != "INVALID_INPUT":
            raise
        raise not_found() from None
    if session.execute(query.where(Donation.id == donation.id)).first() is None:
        raise not_found()


def shared_phone(organisation: Organisation) -> str | None:
    contact = organisation.pickup_contact or {}
    return contact.get("phone") if contact.get("share_phone") else None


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
    result = session.execute(query).one_or_none()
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


def fingerprint(org_id: str, target: str, radius_km: int | None = None) -> bytes:
    # Preserve fingerprints for cancellations and reservations using the default.
    return sha256(
        dumps([org_id, target, radius_km], separators=(",", ":")).encode()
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
    row: Reservation,
    items,
    food_name: str | None,
    category: str | None,
    name: str,
    now: datetime,
) -> ReservationSummary:
    elapsed = row.status == "ACTIVE" and row.expires_at <= now
    ended = row.expires_at if elapsed else row.ended_at
    return ReservationSummary(
        id=row.id,
        donation_id=row.donation_id,
        items=food_items(items, food_name, category),
        organisation_name=name,
        legacy_pickup=row.servings is not None,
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
        allow_legacy: bool = False,
    ):
        self.database = database
        self.clock = clock
        self.demo_mode = demo_mode
        self.allow_legacy = allow_legacy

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
            if donor.verification_status not in DONOR_ACTIVE_STATUSES:
                raise not_found()
            if donation.food_items is None:
                raise not_found()
            now = self._now()
            key_digest = sha256(key.encode("ascii")).digest()
            digest = fingerprint(
                org_id, target, data.radius_km if data.radius_km != 50 else None
            )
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
                        Reservation.whole_slot == 1,
                    )
                    .with_for_update()
                )
                is not None
            ):
                raise conflict(
                    "DONATION_ALREADY_RESERVED",
                    "This donation has already been reserved.",
                )
            require_discoverable_pickup(
                session,
                self.database,
                actor_id,
                donation,
                location,
                data,
                now,
                self.allow_legacy,
            )
            if donation.pickup_snapshot is None:
                if location is None:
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
                                guidance=REAL_PIN_GUIDANCE
                                if site.id.startswith(REAL_PIN_PREFIX)
                                else site.guidance,
                                allow_handoff=site.allow_handoff,
                            )
                        )
            row = Reservation(
                donation_id=target,
                recipient_org_id=org_id,
                status="ACTIVE",
                expires_at=donation.collection_deadline,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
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
            release_pickups(donation, row.servings or 0, now)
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
            item = summary(
                row,
                donation.food_items,
                donation.food_name,
                donation.category,
                donor.name,
                self._now(),
            )
            reveal = (
                item.status == "ACTIVE"
                and donation.lifecycle == "OPEN"
                and recipient.verification_status == "VERIFIED"
                and donor.verification_status in DONOR_ACTIVE_STATUSES
            )
            return ReservationDetail(
                **item.model_dump(),
                pickup=donation.pickup_snapshot if reveal else None,
                pickup_phone=shared_phone(donor) if reveal else None,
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
                and recipient.verification_status == "VERIFIED"
                and donor.verification_status in DONOR_ACTIVE_STATUSES
            ):
                raise not_found()
            snapshot = session.get(PickupGeoSnapshot, donation_id)
            if snapshot is None:
                return PickupDirections(
                    guidance="Use the address in your confirmed pickup details."
                )
            destination = GeoPoint(
                latitude=float(snapshot.latitude), longitude=float(snapshot.longitude)
            )
            real_pin = (
                snapshot.area_id == REAL_GEOGRAPHY_ID
                or snapshot.guidance == REAL_PIN_GUIDANCE
            )
            return PickupDirections(
                guidance="Open Maps for directions to the pickup location."
                if real_pin
                else snapshot.guidance,
                destination=destination if real_pin or snapshot.allow_handoff else None,
                private_pin=destination
                if snapshot.guidance in {PIN_GUIDANCE, REAL_PIN_GUIDANCE}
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
                select(
                    Reservation,
                    Donation.food_items,
                    Donation.food_name,
                    Donation.category,
                    other.name,
                )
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
                items=[summary(*row, now) for row in rows],
                total=total,
                limit=filters.limit,
                offset=filters.offset,
            )
        return page

    def donor_detail(
        self, actor_id: str, donation_id: UUID, pickup_id: UUID
    ) -> PartnerReservationDetail:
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
            item = summary(
                row,
                donation.food_items,
                donation.food_name,
                donation.category,
                recipient.name,
                self._now(),
            )
            reveal = (
                item.status == "ACTIVE"
                and donation.lifecycle == "OPEN"
                and donor.verification_status in DONOR_ACTIVE_STATUSES
                and recipient.verification_status == "VERIFIED"
            )
            return PartnerReservationDetail(
                **item.model_dump(),
                pickup_phone=shared_phone(recipient) if reveal else None,
            )
