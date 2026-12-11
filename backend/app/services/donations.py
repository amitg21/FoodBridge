from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from json import dumps
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, joinedload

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
    OrganisationMember,
    PickupGeoSnapshot,
    Reservation,
)
from app.schemas.donations import (
    DeclarationDetail,
    DeclarationSummary,
    DiscoveryFilters,
    DiscoveryListing,
    DiscoveryPage,
    DonationCancelled,
    DonationCreated,
    DonationDetail,
    DonationFilters,
    DonationPage,
    DonationPatch,
    DonationSummary,
    SyntheticDonationCreate,
)
from app.schemas.supply_demand import SUPPLY_DEMAND_AUDIT, DonationCreate
from app.services.geography_discovery import (
    discovery_organisation,
    discovery_origin,
    distance_km,
    geography_columns,
    geography_view,
)
from app.services.organisations import active_actor, forbidden, not_found
from app.services.supply_demand import (
    as_utc,
    key_conflict,
    remember,
    saved_key,
    stamp_update,
    write_audit,
)

CREATE = "donation.create"
CANCEL = "donation.cancel"
CREATE_EVENT = "DONATION_CREATED"
CANCEL_EVENT = "DONATION_CANCELLED"
FOOD_FIELDS = {"food_name", "category", "preparation_at", "collection_deadline"}


def invalid_input() -> AuthError:
    return AuthError(422, "INVALID_INPUT", "Invalid request input.")


def unavailable() -> AuthError:
    return AuthError(503, "DEPENDENCY_UNAVAILABLE", "Donation service is unavailable.")


def state_conflict() -> AuthError:
    return AuthError(
        409,
        "DONATION_STATE_CONFLICT",
        "The donation cannot be changed in its current state.",
    )


def require_publication_window(data: DonationCreate, now: datetime) -> None:
    now = as_utc(now)
    if now >= data.collection_deadline or (
        data.preparation_at is not None and data.preparation_at > now
    ):
        raise invalid_input()


def require_editable(donation: Donation, now: datetime) -> None:
    if donation.lifecycle != "OPEN" or donation.collection_deadline <= now:
        raise state_conflict()
    if donation.reserved_servings or donation.completed_servings:
        raise AuthError(
            409,
            "DONATION_QUANTITY_CONFLICT",
            "The donation has reserved or completed servings.",
        )


def membership_for(
    session: Session, actor_id: str, *, lock: bool = False
) -> OrganisationMember | None:
    query = select(OrganisationMember).where(OrganisationMember.user_id == actor_id)
    if lock:
        query = query.with_for_update()
    memberships = session.scalars(query.limit(2)).all()
    if len(memberships) > 1:
        raise unavailable()
    return memberships[0] if memberships else None


def read_scope(session: Session, actor_id: str) -> tuple[bool, str | None]:
    actor = active_actor(session, actor_id)
    if actor.role == "ADMIN":
        return True, None
    if actor.role != "DONOR":
        raise forbidden()
    membership = membership_for(session, actor_id)
    if membership is None:
        return False, None
    organisation = session.get(Organisation, membership.organisation_id)
    if organisation is None or organisation.type != "DONOR":
        return False, None
    return False, organisation.id


def scoped_location_id(session: Session, org_id: str, donation_id: str) -> str | None:
    return session.scalar(
        select(Donation.location_id).where(
            Donation.id == donation_id, Donation.donor_org_id == org_id
        )
    )


def write_scope(
    session: Session, actor_id: str, donation_id: str | None = None
) -> tuple[str, str | None]:
    actor = active_actor(session, actor_id, lock=True)
    if actor.role != "DONOR":
        raise forbidden()
    membership = membership_for(session, actor_id, lock=True)
    if membership is None:
        raise forbidden() if donation_id is None else not_found()
    organisation = session.get(
        Organisation, membership.organisation_id, with_for_update=True
    )
    if organisation is None or organisation.type != "DONOR":
        raise forbidden() if donation_id is None else not_found()
    # The first ordinary read follows the actor, membership and organisation locks.
    location_id = (
        scoped_location_id(session, organisation.id, donation_id)
        if donation_id is not None
        else None
    )
    if donation_id is not None and location_id is None:
        raise not_found()
    if membership.membership_role != "OWNER":
        raise forbidden()
    if organisation.verification_status != "VERIFIED":
        raise AuthError(
            409,
            "ORGANISATION_STATE_CONFLICT",
            "The donor organisation must be verified.",
        )
    return organisation.id, location_id


def lock_locations(session: Session, org_id: str, *location_ids: str) -> None:
    for location_id in sorted(set(location_ids)):
        location = session.get(Location, location_id, with_for_update=True)
        if location is None or location.organisation_id != org_id:
            raise not_found()


def lock_donation(
    session: Session, org_id: str, donation_id: str, location_id: str
) -> tuple[Donation, FoodSafetyRecord | None]:
    donation = session.get(Donation, donation_id, with_for_update=True)
    if donation is None or donation.donor_org_id != org_id:
        raise not_found()
    if donation.location_id != location_id:
        raise state_conflict()
    declaration = session.scalar(
        select(FoodSafetyRecord)
        .where(FoodSafetyRecord.donation_id == donation_id)
        .with_for_update()
    )
    require_declaration_consistency(donation, declaration)
    return donation, declaration


def donation_fields(
    donation: Donation, now: datetime, *, tracked_pickup: bool = False
) -> dict:
    elapsed = donation.collection_deadline <= now
    reserved = 0 if tracked_pickup and elapsed else donation.reserved_servings
    return {
        "id": donation.id,
        "donor_org_id": donation.donor_org_id,
        "location_id": donation.location_id,
        "food_name": donation.food_name,
        "listing_kind": donation.listing_kind,
        "category": donation.category,
        "lifecycle": donation.lifecycle,
        "total_servings": donation.total_servings,
        "reserved_servings": reserved,
        "completed_servings": donation.completed_servings,
        "available_servings": donation.total_servings
        - reserved
        - donation.completed_servings,
        "preparation_at": as_utc(donation.preparation_at)
        if donation.preparation_at is not None
        else None,
        "collection_deadline": as_utc(donation.collection_deadline),
        "deadline_elapsed": elapsed,
        "created_at": as_utc(donation.created_at),
        "updated_at": as_utc(donation.updated_at),
    }


def require_declaration_consistency(
    donation: Donation, declaration: FoodSafetyRecord | None
) -> None:
    if (
        (donation.listing_kind == "DECLARED" and declaration is None)
        or (
            donation.listing_kind == "SYNTHETIC"
            and (declaration is not None or donation.preparation_at is not None)
        )
        or donation.listing_kind not in {"DECLARED", "SYNTHETIC"}
    ):
        raise unavailable()


def declaration_fields(declaration: FoodSafetyRecord) -> dict:
    return {
        "storage_requirement": declaration.storage_requirement,
        "allergen_codes": sorted(declaration.allergen_codes),
        "allergens_known": bool(declaration.allergens_known),
        "donor_attested_at": as_utc(declaration.donor_attested_at),
    }


def detail(
    donation: Donation,
    declaration: FoodSafetyRecord | None,
    now: datetime,
    *,
    reveal_declaration: bool,
    tracked_pickup: bool = False,
) -> DonationDetail:
    require_declaration_consistency(donation, declaration)
    return DonationDetail(
        **donation_fields(donation, now, tracked_pickup=tracked_pickup),
        has_reservation_history=tracked_pickup,
        safety=DeclarationDetail(
            **declaration_fields(declaration),
            handling_declaration=declaration.handling_declaration
            if reveal_declaration
            else None,
        )
        if declaration is not None
        else None,
    )


def create_values(data: DonationCreate) -> tuple[dict, dict]:
    donation = data.model_dump(exclude={"safety"})
    donation["location_id"] = str(data.location_id)
    if data.preparation_at is not None:
        donation["preparation_at"] = data.preparation_at.replace(tzinfo=None)
    donation["collection_deadline"] = data.collection_deadline.replace(tzinfo=None)
    declaration = data.safety.model_dump(exclude={"attested"})
    declaration["allergen_codes"] = sorted(data.safety.allergen_codes)
    return donation, declaration


def edit_values(
    donation: Donation,
    declaration: FoodSafetyRecord,
    patch: DonationPatch,
    now: datetime,
) -> tuple[dict, dict, bool]:
    current = {
        "location_id": donation.location_id,
        "food_name": donation.food_name,
        "category": donation.category,
        "total_servings": donation.total_servings,
        "preparation_at": as_utc(donation.preparation_at)
        if donation.preparation_at is not None
        else None,
        "collection_deadline": as_utc(donation.collection_deadline),
    }
    current_declaration = {
        "storage_requirement": declaration.storage_requirement,
        "handling_declaration": declaration.handling_declaration,
        "allergen_codes": sorted(declaration.allergen_codes),
        "allergens_known": bool(declaration.allergens_known),
    }
    requested = patch.model_dump(exclude_unset=True, exclude={"safety"})
    proposed_declaration = current_declaration.copy()
    if patch.safety is not None:
        proposed_declaration.update(
            patch.safety.model_dump(exclude_unset=True, exclude={"attested"})
        )
    try:
        merged = DonationCreate.model_validate(
            current | requested | {"safety": proposed_declaration | {"attested": True}}
        )
    except ValidationError:
        raise invalid_input() from None
    require_publication_window(merged, now)
    values, safety_values = create_values(merged)
    changed = {
        name: value
        for name, value in values.items()
        if value != getattr(donation, name)
    }
    safety_changes = {
        name: value
        for name, value in safety_values.items()
        if value != current_declaration[name]
    }
    attestation = bool(changed.keys() & FOOD_FIELDS or safety_changes)
    if attestation and patch.safety is None:
        raise invalid_input()
    if (
        not attestation
        and patch.safety is not None
        and patch.safety.model_fields_set == {"attested"}
    ):
        raise invalid_input()
    return changed, safety_changes, attestation


def request_digest(
    org_id: str, data: DonationCreate | SyntheticDonationCreate | str
) -> bytes:
    if isinstance(data, DonationCreate):
        payload = data.model_dump(mode="json")
        payload["safety"]["allergen_codes"] = sorted(data.safety.allergen_codes)
    elif isinstance(data, SyntheticDonationCreate):
        payload = data.model_dump(mode="json") | {"listing_kind": "SYNTHETIC"}
    else:
        payload = {"donation_id": data}
    return sha256(
        dumps(
            {"organisation_id": org_id, "payload": payload},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).digest()


def replay_event(
    session: Session, saved: IdempotencyKey, actor_id: str, org_id: str, action: str
) -> AuditLog:
    event = session.get(AuditLog, saved.safe_result_reference)
    if (
        event is None
        or event.actor_user_id != actor_id
        or event.action != action
        or event.entity_type != "donation"
        or not isinstance(event.sanitized_metadata, dict)
    ):
        raise unavailable()
    # Replay must contain the recorded lifecycle, including when the typed contract has defaults.
    expected = {"organisation_id", "to_lifecycle"}
    if action == CANCEL_EVENT:
        expected |= {"from_lifecycle", "reason_code"}
    if event.sanitized_metadata.keys() != expected:
        raise unavailable()
    try:
        validated = SUPPLY_DEMAND_AUDIT.validate_python(
            {
                "action": event.action,
                "actor_user_id": event.actor_user_id,
                "entity_id": event.entity_id,
                "sanitized_metadata": event.sanitized_metadata,
            }
        )
    except ValidationError:
        raise unavailable() from None
    if str(validated.sanitized_metadata.organisation_id) != org_id:
        raise not_found()
    return event


class DonationService:
    def __init__(
        self,
        database: Database,
        clock: Callable[[], datetime] = utc_now,
        *,
        demo_mode: bool = False,
    ) -> None:
        self.database = database
        self.clock = clock
        self.demo_mode = demo_mode

    def _now(self) -> datetime:
        return as_utc(self.clock()).replace(tzinfo=None)

    def require_demo(self) -> None:
        if not self.demo_mode:
            raise not_found()

    def discovery_query(
        self,
        session: Session,
        actor_id: str,
        filters: DiscoveryFilters,
        *,
        include_reservation: bool = False,
    ):
        self.require_demo()
        organisation = discovery_organisation(session, actor_id, "RECIPIENT")
        distance = distance_km(discovery_origin(session, organisation, filters))
        available = (
            Donation.total_servings
            - Donation.reserved_servings
            - Donation.completed_servings
        )
        now = self._now()
        effective_area = case(
            (Donation.pickup_snapshot.is_(None), GeoFixtureSite.area_id),
            else_=PickupGeoSnapshot.area_id,
        )
        query = (
            select(
                Donation.id,
                Donation.food_name,
                Donation.category,
                Organisation.name.label("donor_display_name"),
                available.label("available_servings"),
                Donation.collection_deadline,
                *geography_columns(distance),
            )
            .join(Organisation, Organisation.id == Donation.donor_org_id)
            .join(
                Location,
                (Location.id == Donation.location_id)
                & (Location.organisation_id == Donation.donor_org_id),
            )
            .outerjoin(PickupGeoSnapshot, PickupGeoSnapshot.donation_id == Donation.id)
            .outerjoin(
                GeoFixtureSite, GeoFixtureSite.id == Location.geo_fixture_site_id
            )
            .join(GeoArea, GeoArea.id == effective_area)
            .where(
                Donation.listing_kind == "SYNTHETIC",
                Donation.lifecycle == "OPEN",
                Donation.collection_deadline > now,
                available >= filters.min_available_servings,
                Donation.preparation_at.is_(None),
                ~Donation.safety_record.has(),
                Organisation.type == "DONOR",
                Organisation.verification_status == "VERIFIED",
                GeoArea.city_id == filters.city_id,
            )
        )
        if filters.category is not None:
            query = query.where(Donation.category == filters.category)
        if filters.mode == "nearby":
            query = query.where(distance <= (filters.radius_km or 10)).order_by(
                distance
            )
        if include_reservation:
            query = query.add_columns(
                select(Reservation.id)
                .where(
                    Reservation.donation_id == Donation.id,
                    Reservation.recipient_org_id == organisation.id,
                    Reservation.active_slot == 1,
                    Reservation.expires_at > now,
                )
                .exists()
                .label("has_active_reservation")
            )
        return query

    @staticmethod
    def discovery_listing(row) -> DiscoveryListing:
        return DiscoveryListing(
            id=row["id"],
            food_name=row["food_name"],
            category=row["category"],
            donor_display_name=row["donor_display_name"],
            available_servings=row["available_servings"],
            collection_deadline=as_utc(row["collection_deadline"]),
            geography=geography_view(row),
            has_active_reservation=row.get("has_active_reservation", False),
        )

    def discover(self, actor_id: str, filters: DiscoveryFilters) -> DiscoveryPage:
        with self.database.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            query = self.discovery_query(session, actor_id, filters)
            total = session.scalar(
                select(func.count()).select_from(query.order_by(None).subquery())
            )
            rows = session.execute(
                query.order_by(Donation.collection_deadline, Donation.id)
                .limit(filters.limit)
                .offset(filters.offset)
            ).mappings()
            return DiscoveryPage(
                items=[self.discovery_listing(row) for row in rows],
                total=total,
                limit=filters.limit,
                offset=filters.offset,
            )

    def discover_one(
        self, actor_id: str, donation_id: UUID, filters: DiscoveryFilters
    ) -> DiscoveryListing:
        with self.database.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            row = (
                session.execute(
                    self.discovery_query(
                        session, actor_id, filters, include_reservation=True
                    ).where(Donation.id == str(donation_id))
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise not_found()
            return self.discovery_listing(row)

    def list(self, actor_id: str, filters: DonationFilters) -> DonationPage:
        with self.database.sessions() as session:
            # Set isolation on a fresh connection before even the first scope query.
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            administrator, org_id = read_scope(session, actor_id)
            pagination = {"limit": filters.limit, "offset": filters.offset}
            if not administrator and org_id is None:
                return DonationPage(items=[], total=0, **pagination)
            scope = []
            if not administrator:
                scope.append(Donation.donor_org_id == org_id)
            if filters.lifecycle is not None:
                scope.append(Donation.lifecycle == filters.lifecycle)
            if filters.category is not None:
                scope.append(Donation.category == filters.category)
            now = self._now()
            if filters.view is not None:
                # Before the shared pickup deadline, reserved plus available
                # is total minus completed. The quantity check permits either.
                actionable = (
                    (Donation.lifecycle == "OPEN")
                    & (Donation.collection_deadline > now)
                    & (Donation.completed_servings < Donation.total_servings)
                )
                scope.append(actionable if filters.view == "active" else ~actionable)
            total = session.scalar(
                select(func.count()).select_from(Donation).where(*scope)
            )
            rows = session.execute(
                select(Donation, Donation.pickup_snapshot.is_not(None))
                .options(
                    joinedload(Donation.safety_record).defer(
                        FoodSafetyRecord.handling_declaration
                    )
                )
                .where(*scope)
                .order_by(Donation.created_at.desc(), Donation.id.desc())
                .limit(filters.limit)
                .offset(filters.offset)
            ).all()
            items = []
            for donation, tracked_pickup in rows:
                declaration = donation.safety_record
                require_declaration_consistency(donation, declaration)
                items.append(
                    DonationSummary(
                        **donation_fields(donation, now, tracked_pickup=tracked_pickup),
                        safety=DeclarationSummary(**declaration_fields(declaration))
                        if declaration is not None
                        else None,
                    )
                )
            return DonationPage(items=items, total=total, **pagination)

    def get(self, actor_id: str, donation_id: UUID) -> DonationDetail:
        with self.database.sessions() as session:
            administrator, org_id = read_scope(session, actor_id)
            declaration = joinedload(Donation.safety_record)
            query = select(Donation, Donation.pickup_snapshot.is_not(None)).where(
                Donation.id == str(donation_id)
            )
            if administrator:
                declaration = declaration.defer(FoodSafetyRecord.handling_declaration)
            else:
                query = query.where(Donation.donor_org_id == org_id)
            row = session.execute(query.options(declaration)).one_or_none()
            if row is None:
                raise not_found()
            donation, tracked_pickup = row
            return detail(
                donation,
                donation.safety_record,
                self._now(),
                reveal_declaration=not administrator,
                tracked_pickup=tracked_pickup,
            )

    def create(
        self, actor_id: str, key: str, data: DonationCreate | SyntheticDonationCreate
    ) -> tuple[DonationCreated, bool]:
        synthetic = isinstance(data, SyntheticDonationCreate)
        kind = "SYNTHETIC" if synthetic else "DECLARED"
        if synthetic:
            self.require_demo()
        with self.database.sessions.begin() as session:
            org_id, _ = write_scope(session, actor_id)
            fingerprint = request_digest(org_id, data)
            digest = sha256(key.encode("ascii")).digest()
            saved = saved_key(session, actor_id, CREATE, digest)
            if saved is not None and saved.expires_at > self._now():
                event = replay_event(session, saved, actor_id, org_id, CREATE_EVENT)
                if saved.request_digest != fingerprint:
                    lock_locations(session, org_id, str(data.location_id))
                    raise key_conflict()
                # Use the current location, since the original donation may have moved.
                location_id = scoped_location_id(session, org_id, event.entity_id)
                if location_id is None:
                    raise unavailable()
                lock_locations(session, org_id, location_id)
                donation, _ = lock_donation(
                    session, org_id, event.entity_id, location_id
                )
                if (
                    event.created_at != donation.created_at
                    or donation.listing_kind != kind
                ):
                    raise unavailable()
                return DonationCreated(
                    id=donation.id, created_at=as_utc(event.created_at)
                ), True

            lock_locations(session, org_id, str(data.location_id))
            now = self._now()
            if isinstance(data, SyntheticDonationCreate):
                if data.collection_deadline <= as_utc(now):
                    raise invalid_input()
                values = data.model_dump() | {
                    "location_id": str(data.location_id),
                    "collection_deadline": data.collection_deadline.replace(
                        tzinfo=None
                    ),
                }
            else:
                require_publication_window(data, now)
                values, declaration = create_values(data)
            donation = Donation(
                **values,
                listing_kind=kind,
                donor_org_id=org_id,
                created_at=now,
                updated_at=now,
            )
            if isinstance(data, DonationCreate):
                donation.safety_record = FoodSafetyRecord(
                    **declaration, donor_attested_at=now, created_at=now, updated_at=now
                )
            session.add(donation)
            session.flush()
            event = write_audit(
                session, CREATE_EVENT, actor_id, org_id, donation.id, now
            )
            remember(session, saved, actor_id, CREATE, digest, fingerprint, event, now)
            return DonationCreated(id=donation.id, created_at=as_utc(now)), False

    def update(
        self, actor_id: str, donation_id: UUID, patch: DonationPatch
    ) -> DonationDetail:
        with self.database.sessions.begin() as session:
            target = str(donation_id)
            org_id, location_id = write_scope(session, actor_id, target)
            lock_locations(
                session, org_id, location_id, str(patch.location_id or location_id)
            )
            donation, declaration = lock_donation(session, org_id, target, location_id)
            now = self._now()
            require_editable(donation, now)
            if declaration is not None:
                changes, safety_changes, attestation = edit_values(
                    donation, declaration, patch, now
                )
            else:
                self.require_demo()
                if donation.pickup_snapshot is not None:
                    raise state_conflict()
                if patch.model_fields_set & {"preparation_at", "safety"}:
                    raise invalid_input()
                changes = patch.model_dump(exclude_unset=True)
                if patch.location_id is not None:
                    changes["location_id"] = str(patch.location_id)
                if patch.collection_deadline is not None:
                    if patch.collection_deadline <= as_utc(now):
                        raise invalid_input()
                    changes["collection_deadline"] = patch.collection_deadline.replace(
                        tzinfo=None
                    )
                changes = {
                    key: value
                    for key, value in changes.items()
                    if value != getattr(donation, key)
                }
                safety_changes, attestation = {}, False
            if changes or safety_changes:
                for name, value in changes.items():
                    setattr(donation, name, value)
                for name, value in safety_changes.items():
                    setattr(declaration, name, value)
                fields = sorted(changes.keys() | safety_changes.keys())
                if attestation:
                    declaration.donor_attested_at = now
                    stamp_update(declaration, now)
                    fields.append("attested")
                stamp_update(donation, now)
                write_audit(
                    session,
                    "DONATION_UPDATED",
                    actor_id,
                    org_id,
                    target,
                    now,
                    changed_fields=fields,
                )
                session.flush()
            return detail(donation, declaration, now, reveal_declaration=True)

    def cancel(
        self, actor_id: str, donation_id: UUID, key: str
    ) -> tuple[DonationCancelled, bool]:
        with self.database.sessions.begin() as session:
            target = str(donation_id)
            org_id, location_id = write_scope(session, actor_id, target)
            lock_locations(session, org_id, location_id)
            donation, _ = lock_donation(session, org_id, target, location_id)
            if donation.listing_kind == "SYNTHETIC":
                self.require_demo()
            digest = sha256(key.encode("ascii")).digest()
            fingerprint = request_digest(org_id, target)
            saved = saved_key(session, actor_id, CANCEL, digest)
            now = self._now()
            if saved is not None and saved.expires_at > now:
                event = replay_event(session, saved, actor_id, org_id, CANCEL_EVENT)
                if saved.request_digest != fingerprint:
                    raise key_conflict()
                if (
                    event.entity_id != target
                    or event.created_at != donation.updated_at
                    or donation.lifecycle != "CANCELLED"
                ):
                    raise unavailable()
                return DonationCancelled(
                    id=donation_id, cancelled_at=as_utc(event.created_at)
                ), True

            require_editable(donation, now)
            donation.lifecycle = "CANCELLED"
            stamp_update(donation, now)
            event = write_audit(
                session,
                CANCEL_EVENT,
                actor_id,
                org_id,
                target,
                now,
                from_lifecycle="OPEN",
            )
            remember(session, saved, actor_id, CANCEL, digest, fingerprint, event, now)
            return DonationCancelled(id=donation_id, cancelled_at=as_utc(now)), False
