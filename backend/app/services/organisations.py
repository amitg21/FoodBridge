from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.auth_security import AuthError, invalid_auth, utc_now
from app.core.database import Database
from app.models import (
    AuditLog,
    Donation,
    GeoArea,
    GeoFixtureSite,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
    OrganisationPrimaryLocation,
    Reservation,
    ReservationOtpIssuance,
    User,
)
from app.schemas.geography import (
    OwnedLocationGeography,
    VerificationSubmissionResult,
    VerificationSubmissionView,
)
from app.schemas.organisations import (
    LocationCreate,
    LocationFilters,
    LocationPage,
    LocationPatch,
    LocationSummary,
    LocationView,
    OrganisationContact,
    OrganisationContactDetails,
    OrganisationCreate,
    OrganisationPatch,
    OrganisationView,
    OwnOrganisationView,
    SavedPrimaryLocation,
    VerificationQueue,
    VerificationQueueItem,
    VerificationRequest,
    VerificationResult,
    VerificationSubmission,
)
from app.services.geography_places import (
    REAL_PIN_PREFIX,
    assign_fixture,
    canonical_location_matches,
    discard_unused_pin,
    invalid_geography,
    location_assignment,
    matches_fixture,
    point,
    primary_area,
    primary_geography,
    resolve_location,
    verification_submission_view,
)
from app.services.supply_demand import as_utc, key_conflict, remember, saved_key

VERIFICATION_OPERATION = "organisation.verify"
VERIFICATION_TRANSITIONS = {
    ("PENDING", "APPROVE"): "VERIFIED",
    ("PENDING", "REJECT"): "REJECTED",
    ("VERIFIED", "SUSPEND"): "SUSPENDED",
    ("REJECTED", "APPROVE"): "VERIFIED",
    ("SUSPENDED", "APPROVE"): "VERIFIED",
}
VERIFICATION_EVENT = "ORGANISATION_VERIFICATION"
SUBMIT_VERIFICATION = "organisation.verification.submit"
SUBMISSION_EVENT = "ORGANISATION_VERIFICATION_SUBMITTED"
DONOR_ACTIVE_STATUSES = ("PENDING", "VERIFIED")
DONOR_MODERATION_TRANSITIONS = {
    ("PENDING", "SUSPEND"): "SUSPENDED",
    ("VERIFIED", "SUSPEND"): "SUSPENDED",
    ("REJECTED", "APPROVE"): "PENDING",
    ("SUSPENDED", "APPROVE"): "PENDING",
}


def published_pickup_location(session: Session, location_id: str) -> bool:
    return bool(
        session.scalar(
            select(
                select(Donation.id)
                .where(
                    Donation.location_id == location_id,
                    Donation.food_items.is_not(None),
                )
                .exists()
            )
        )
    )


def preserve_current_pickup_codes(
    session: Session, organisation: Organisation, old_version: int, now: datetime
) -> None:
    if organisation.type == "DONOR":
        pickups = (
            select(Reservation.id)
            .join(Donation, Donation.id == Reservation.donation_id)
            .where(Donation.donor_org_id == organisation.id)
        )
        version = ReservationOtpIssuance.donor_version
    else:
        pickups = select(Reservation.id).where(
            Reservation.recipient_org_id == organisation.id
        )
        version = ReservationOtpIssuance.recipient_version
    pickups = pickups.where(
        Reservation.status == "ACTIVE", Reservation.expires_at > now
    )
    session.execute(
        update(ReservationOtpIssuance)
        .where(
            ReservationOtpIssuance.reservation_id.in_(pickups),
            ReservationOtpIssuance.current_slot == 1,
            ReservationOtpIssuance.expires_at > now,
            version == old_version,
        )
        .values({version: organisation.verification_version})
    )


def forbidden() -> AuthError:
    return AuthError(403, "FORBIDDEN", "This action is not permitted.")


def not_found() -> AuthError:
    return AuthError(404, "NOT_FOUND", "Resource not found.")


def active_actor(session: Session, user_id: str, *, lock: bool = False) -> User:
    actor = session.get(User, user_id, with_for_update=lock)
    if actor is None or not actor.is_active:
        raise invalid_auth()
    return actor


def scoped_organisation(
    session: Session,
    actor: User,
    organisation_id: str,
    *,
    write: bool = False,
    admin_read: bool = False,
) -> Organisation:
    if admin_read and not write and actor.role == "ADMIN":
        organisation = session.get(Organisation, organisation_id)
        if organisation is None:
            raise not_found()
        return organisation

    membership = session.scalar(
        select(OrganisationMember).where(
            OrganisationMember.user_id == actor.id,
            OrganisationMember.organisation_id == organisation_id,
        )
    )
    if membership is None:
        raise not_found()
    organisation = session.get(Organisation, organisation_id, with_for_update=write)
    if organisation is None or organisation.type != actor.role:
        raise not_found()
    if write and membership.membership_role != "OWNER":
        raise forbidden()
    return organisation


def organisation_view(row: Organisation) -> OrganisationView:
    return OrganisationView(
        id=row.id,
        name=row.name,
        type=row.type,
        verification_status=row.verification_status,
        verification_version=row.verification_version,
        verified_at=row.verified_at.replace(tzinfo=UTC)
        if row.verified_at is not None
        else None,
    )


def location_view(row: Location) -> LocationView:
    return LocationView(
        id=row.id,
        organisation_id=row.organisation_id,
        label=row.label,
        address_private=row.address_private,
        latitude=row.latitude,
        longitude=row.longitude,
    )


def verification_result(event: AuditLog) -> VerificationResult:
    return VerificationResult(
        id=event.entity_id,
        verification_status=event.sanitized_metadata["to_status"],
        verification_version=event.sanitized_metadata.get("verification_version", 0),
        verified_by=event.actor_user_id,
        verified_at=event.created_at.replace(tzinfo=UTC),
    )


def verification_digest(organisation_id: UUID, data: VerificationRequest) -> bytes:
    # These fields occupy a fixed order and their validated values cannot contain a separator.
    payload = f"{organisation_id}:{data.action}:{data.expected_status}:{data.reason}"
    # Omission reproduces the pre-0004 fingerprint for an existing replay only.
    if data.expected_version is not None:
        payload += f":{data.expected_version}"
    return sha256(payload.encode("ascii")).digest()


def require_location_writable(organisation: Organisation) -> None:
    if organisation.verification_status not in {"PENDING", "VERIFIED"}:
        raise AuthError(
            409,
            "ORGANISATION_STATE_CONFLICT",
            "The organisation cannot update locations in its current state.",
        )


def submission_result(event: AuditLog) -> VerificationSubmissionResult:
    return VerificationSubmissionResult(id=event.entity_id, **event.sanitized_metadata)


def primary_has_active_pickups(
    session: Session, organisation_id: str, now: datetime
) -> bool:
    return (
        session.scalar(
            select(Reservation.id)
            .join(Donation, Donation.id == Reservation.donation_id)
            .where(
                or_(
                    Reservation.recipient_org_id == organisation_id,
                    Donation.donor_org_id == organisation_id,
                ),
                Reservation.status == "ACTIVE",
                Reservation.expires_at > now,
            )
            .limit(1)
        )
        is not None
    )


def set_area_publication(row: Location, role: str, enabled: bool) -> None:
    if enabled and (role != "RECIPIENT" or row.geo_fixture_site_id is None):
        raise invalid_geography()
    row.publish_coarse_area = enabled


class OrganisationService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def get_own(self, actor_id: str) -> OwnOrganisationView | None:
        with self.database.sessions() as session:
            actor = active_actor(session, actor_id)
            if actor.role not in {"DONOR", "RECIPIENT"}:
                return None
            result = session.execute(
                select(Organisation, OrganisationMember.membership_role)
                .join(
                    OrganisationMember,
                    OrganisationMember.organisation_id == Organisation.id,
                )
                .where(
                    OrganisationMember.user_id == actor.id,
                    Organisation.type == actor.role,
                )
            ).one_or_none()
            if result is None:
                return None
            organisation, membership_role = result
            return OwnOrganisationView(
                organisation=organisation_view(organisation),
                membership_role=membership_role,
                location_review=verification_submission_view(session, organisation),
            )

    def create(self, actor_id: str, data: OrganisationCreate) -> OrganisationView:
        with self.database.sessions.begin() as session:
            actor = active_actor(session, actor_id, lock=True)
            if actor.role != data.type:
                raise forbidden()
            membership = session.scalar(
                select(OrganisationMember.id)
                .where(OrganisationMember.user_id == actor.id)
                .limit(1)
            )
            if membership is not None:
                raise AuthError(
                    409,
                    "ORGANISATION_MEMBERSHIP_CONFLICT",
                    "This account already belongs to an organisation.",
                )
            organisation = Organisation(
                name=data.name, type=data.type, verification_status="PENDING"
            )
            session.add(
                OrganisationMember(
                    user=actor, organisation=organisation, membership_role="OWNER"
                )
            )
            session.flush()
            return organisation_view(organisation)

    def get(self, actor_id: str, organisation_id: UUID) -> OrganisationView:
        with self.database.sessions() as session:
            actor = active_actor(session, actor_id)
            return organisation_view(
                scoped_organisation(
                    session, actor, str(organisation_id), admin_read=True
                )
            )

    def update(
        self, actor_id: str, organisation_id: UUID, data: OrganisationPatch
    ) -> OrganisationView:
        with self.database.sessions.begin() as session:
            actor = active_actor(session, actor_id, lock=True)
            row = scoped_organisation(session, actor, str(organisation_id), write=True)
            row.name = data.name
            return organisation_view(row)

    def contact(
        self,
        actor_id: str,
        organisation_id: UUID,
        data: OrganisationContact | None = None,
    ) -> OrganisationContactDetails:
        with self.database.sessions.begin() as session:
            actor = active_actor(session, actor_id, lock=data is not None)
            row = scoped_organisation(
                session, actor, str(organisation_id), write=data is not None
            )
            if data is not None:
                row.pickup_contact = data.model_dump()
            label = session.scalar(
                select(Location.label)
                .join(
                    OrganisationPrimaryLocation,
                    OrganisationPrimaryLocation.location_id == Location.id,
                )
                .where(
                    OrganisationPrimaryLocation.organisation_id == row.id,
                    Location.organisation_id == row.id,
                )
            )
            return OrganisationContactDetails(
                **(row.pickup_contact or {}), primary_location_label=label
            )

    def get_primary_location(
        self, actor_id: str, organisation_id: UUID
    ) -> SavedPrimaryLocation | None:
        with self.database.sessions() as session:
            actor = active_actor(session, actor_id)
            organisation = scoped_organisation(session, actor, str(organisation_id))
            row = session.execute(
                select(
                    Location.id,
                    Location.label,
                    Location.publish_coarse_area,
                    GeoFixtureSite,
                )
                .select_from(Location)
                .join(
                    OrganisationPrimaryLocation,
                    OrganisationPrimaryLocation.location_id == Location.id,
                )
                .outerjoin(
                    GeoFixtureSite,
                    (GeoFixtureSite.id == Location.geo_fixture_site_id)
                    & canonical_location_matches(),
                )
                .where(
                    OrganisationPrimaryLocation.organisation_id == organisation.id,
                    Location.organisation_id == organisation.id,
                )
            ).one_or_none()
            if row is None:
                return None
            location_id, label, published, site = row
            return SavedPrimaryLocation(
                id=location_id,
                label=label,
                point=point(site) if site is not None else None,
                publish_coarse_area=published,
            )

    def verify(
        self,
        actor_id: str,
        organisation_id: UUID,
        key: str,
        data: VerificationRequest,
    ) -> VerificationResult:
        key_digest = sha256(key.encode("ascii")).digest()
        fingerprint = verification_digest(organisation_id, data)
        with self.database.sessions.begin() as session:
            actor = active_actor(session, actor_id, lock=True)
            if actor.role != "ADMIN":
                raise forbidden()

            # The actor lock serializes index lookup and insertion even for a key that does not exist yet.
            saved = session.scalar(
                select(IdempotencyKey).where(
                    IdempotencyKey.user_id == actor.id,
                    IdempotencyKey.operation == VERIFICATION_OPERATION,
                    IdempotencyKey.key == key_digest,
                )
            )
            now = utc_now()
            if saved is not None and saved.expires_at > now:
                if saved.request_digest != fingerprint:
                    raise AuthError(
                        409,
                        "IDEMPOTENCY_CONFLICT",
                        "The idempotency key was used for a different request.",
                    )
                event = session.get(AuditLog, saved.safe_result_reference)
                if (
                    event is None
                    or event.actor_user_id != actor.id
                    or event.entity_id != str(organisation_id)
                    or event.action != VERIFICATION_EVENT
                ):
                    raise AuthError(
                        503,
                        "DEPENDENCY_UNAVAILABLE",
                        "Verification result is unavailable.",
                    )
                return verification_result(event)

            if data.expected_version is None:
                raise AuthError(422, "INVALID_INPUT", "Invalid request input.")

            row = session.get(Organisation, str(organisation_id), with_for_update=True)
            if row is None:
                raise not_found()
            previous = row.verification_status
            donor_moderation = row.type == "DONOR"
            transitions = (
                DONOR_MODERATION_TRANSITIONS
                if donor_moderation
                else VERIFICATION_TRANSITIONS
            )
            if donor_moderation and (
                data.action == "REJECT"
                or (data.action == "APPROVE" and previous in DONOR_ACTIVE_STATUSES)
            ):
                raise forbidden()
            target = transitions.get((previous, data.action))
            if (
                previous != data.expected_status
                or row.verification_version != data.expected_version
                or target is None
            ):
                raise AuthError(
                    409,
                    "VERIFICATION_STATE_CONFLICT",
                    "The verification decision conflicts with the current state.",
                )

            primary = session.get(
                OrganisationPrimaryLocation, row.id, with_for_update=True
            )
            if data.action == "APPROVE" and (
                primary is None
                or primary.review_version != row.verification_version
                or not (
                    primary.review_state == "SUBMITTED"
                    or (previous == "SUSPENDED" and primary.review_state == "APPROVED")
                    or (previous == "REJECTED" and primary.review_state == "REJECTED")
                )
                or primary_area(session, primary) is None
            ):
                raise AuthError(
                    409,
                    "VERIFICATION_SUBMISSION_REQUIRED",
                    "Submit a valid location for review first.",
                )

            now = utc_now()
            row.verification_status = target
            row.verification_version += 1
            row.verified_by = None if donor_moderation else actor.id
            row.verified_at = None if donor_moderation else now
            if primary is not None:
                primary.review_version = row.verification_version
                if data.action in {"APPROVE", "REJECT"}:
                    primary.review_state = (
                        "APPROVED" if data.action == "APPROVE" else "REJECTED"
                    )
            event = AuditLog(
                actor_user_id=actor.id,
                action=VERIFICATION_EVENT,
                entity_type="organisation",
                entity_id=row.id,
                created_at=now,
                sanitized_metadata={
                    "from_status": previous,
                    "to_status": target,
                    "verification_version": row.verification_version,
                    "reason": data.reason,
                },
            )
            session.add(event)
            session.flush()
            if saved is None:
                saved = IdempotencyKey(
                    user_id=actor.id, operation=VERIFICATION_OPERATION, key=key_digest
                )
                session.add(saved)
            saved.request_digest = fingerprint
            saved.safe_result_reference = event.id
            saved.expires_at = now + timedelta(hours=24)
            return verification_result(event)

    def get_verification_submission(
        self, actor_id: str, organisation_id: UUID
    ) -> VerificationSubmissionView:
        with self.database.sessions() as session:
            actor = active_actor(session, actor_id)
            row = scoped_organisation(
                session, actor, str(organisation_id), admin_read=True
            )
            return verification_submission_view(
                session, row, include_submitted_area=True
            )

    def verification_queue(
        self, actor_id: str, limit: int, offset: int
    ) -> VerificationQueue:
        with self.database.sessions() as session:
            if active_actor(session, actor_id).role != "ADMIN":
                raise forbidden()
            query = (
                select(
                    Organisation,
                    OrganisationPrimaryLocation.submitted_at,
                    GeoArea,
                    GeoFixtureSite,
                )
                .select_from(Organisation)
                .join(
                    OrganisationPrimaryLocation,
                    OrganisationPrimaryLocation.organisation_id == Organisation.id,
                )
                .join(Location, Location.id == OrganisationPrimaryLocation.location_id)
                .join(GeoFixtureSite, GeoFixtureSite.id == Location.geo_fixture_site_id)
                .join(GeoArea, GeoArea.id == GeoFixtureSite.area_id)
                .where(
                    Organisation.type == "RECIPIENT",
                    Organisation.verification_status.in_(("PENDING", "SUSPENDED")),
                    OrganisationPrimaryLocation.review_state == "SUBMITTED",
                    OrganisationPrimaryLocation.review_version
                    == Organisation.verification_version,
                    Location.organisation_id == Organisation.id,
                    canonical_location_matches(),
                )
                .order_by(
                    OrganisationPrimaryLocation.submitted_at.desc(), Organisation.id
                )
                .offset(offset)
                .limit(limit + 1)
            )
            rows = session.execute(query).all()
            return VerificationQueue(
                items=[
                    VerificationQueueItem(
                        id=org.id,
                        name=org.name,
                        type=org.type,
                        verification_status=org.verification_status,
                        verification_version=org.verification_version,
                        submitted_at=as_utc(submitted_at),
                        primary=primary_geography(area, site),
                    )
                    for org, submitted_at, area, site in rows[:limit]
                ],
                next_offset=offset + limit
                if len(rows) > limit and offset + limit <= 10_000
                else None,
            )

    def submit_verification(
        self,
        actor_id: str,
        organisation_id: UUID,
        key: str,
        data: VerificationSubmission,
    ) -> tuple[VerificationSubmissionResult, bool]:
        key_digest = sha256(key.encode("ascii")).digest()
        digest = sha256(
            dumps(
                [str(organisation_id), data.model_dump(mode="json")], sort_keys=True
            ).encode()
        ).digest()
        with self.database.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            actor = active_actor(session, actor_id, lock=True)
            row = scoped_organisation(session, actor, str(organisation_id), write=True)
            now = utc_now()
            saved = saved_key(session, actor_id, SUBMIT_VERIFICATION, key_digest)
            if saved is not None and saved.expires_at > now:
                if saved.request_digest != digest:
                    raise key_conflict()
                event = session.get(AuditLog, saved.safe_result_reference)
                if (
                    event is None
                    or event.actor_user_id != actor_id
                    or event.entity_id != row.id
                    or event.entity_type != "organisation"
                    or event.action != SUBMISSION_EVENT
                ):
                    raise AuthError(
                        503,
                        "DEPENDENCY_UNAVAILABLE",
                        "Verification submission result is unavailable.",
                    )
                return submission_result(event), True

            if row.verification_version != data.expected_verification_version:
                raise AuthError(
                    409,
                    "VERIFICATION_STATE_CONFLICT",
                    "Refresh the organisation before submitting.",
                )
            site = resolve_location(session, row.id, data.fixture)
            primary = session.get(
                OrganisationPrimaryLocation, row.id, with_for_update=True
            )
            previous = session.get(Location, primary.location_id) if primary else None
            location = (
                previous
                if data.location_id is None
                and previous
                and matches_fixture(previous, site)
                else None
            )
            if data.location_id is not None:
                location = session.get(
                    Location, str(data.location_id), with_for_update=True
                )
                if location is None or location.organisation_id != row.id:
                    raise not_found()

            material = previous is None or not matches_fixture(previous, site)
            if (
                location is not None
                and (previous is None or location.id != previous.id)
                and not matches_fixture(location, site)
            ):
                material = True
            already_verified = row.verification_status == "VERIFIED"
            donor_pin = (
                row.type == "DONOR"
                and row.verification_status in DONOR_ACTIVE_STATUSES
                and site.id.startswith(REAL_PIN_PREFIX)
            )
            if (
                material
                and not already_verified
                and not donor_pin
                and primary_has_active_pickups(session, row.id, now)
            ):
                raise AuthError(
                    409,
                    "PRIMARY_LOCATION_ACTIVE_PICKUPS",
                    "Resolve existing pickups before changing your location.",
                )
            if (
                location is not None
                and (
                    not matches_fixture(location, site)
                    or (data.label is not None and data.label != location.label)
                )
                and published_pickup_location(session, location.id)
            ):
                location = Location(
                    organisation_id=row.id, label=data.label or location.label
                )
                session.add(location)
            elif location is None:
                location = Location(organisation_id=row.id, label=data.label)
                session.add(location)
            elif data.label is not None:
                location.label = data.label
            previous_site_id = location.geo_fixture_site_id
            assign_fixture(location, site)
            if previous_site_id != site.id:
                discard_unused_pin(session, previous_site_id)
            set_area_publication(location, actor.role, data.publish_coarse_area)
            session.flush()

            primary_changed = (
                material
                or primary is None
                or primary.review_state == "REJECTED"
                or (donor_pin and primary.review_state != "APPROVED")
            )
            if primary_changed:
                old_version = row.verification_version
                row.verification_version += 1
                if already_verified or donor_pin:
                    preserve_current_pickup_codes(session, row, old_version, now)
                donor_restricted = (
                    row.type == "DONOR" and row.verification_status == "REJECTED"
                )
                if (
                    not already_verified
                    and not donor_restricted
                    and row.verification_status != "SUSPENDED"
                ):
                    row.verification_status = "PENDING"
                    row.verified_at = None
                    row.verified_by = None
                if primary is None:
                    primary = OrganisationPrimaryLocation(organisation_id=row.id)
                    session.add(primary)
                primary.review_state = (
                    "APPROVED" if already_verified or donor_pin else "SUBMITTED"
                )
                primary.review_version = row.verification_version
                primary.submitted_at = now
            primary.location_id = location.id
            event = AuditLog(
                actor_user_id=actor_id,
                action=SUBMISSION_EVENT,
                entity_type="organisation",
                entity_id=row.id,
                created_at=now,
                sanitized_metadata={
                    "review_state": primary.review_state,
                    "verification_status": row.verification_status,
                    "verification_version": row.verification_version,
                },
            )
            session.add(event)
            remember(
                session,
                saved,
                actor_id,
                SUBMIT_VERIFICATION,
                key_digest,
                digest,
                event,
                now,
            )
            return submission_result(event), False

    def list_locations(self, actor_id: str, filters: LocationFilters) -> LocationPage:
        with self.database.sessions() as session:
            # Set isolation before checking the account or starting the snapshot.
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            actor = active_actor(session, actor_id)
            if actor.role not in {"DONOR", "RECIPIENT"}:
                raise forbidden()

            organisation_id = session.scalars(
                select(Organisation.id)
                .join(
                    OrganisationMember,
                    OrganisationMember.organisation_id == Organisation.id,
                )
                .where(
                    OrganisationMember.user_id == actor.id,
                    OrganisationMember.membership_role.in_(("OWNER", "MEMBER")),
                    Organisation.type == actor.role,
                )
                .limit(2)
            ).one_or_none()
            if organisation_id is None:
                return LocationPage(
                    items=[], limit=filters.limit, offset=filters.offset, total=0
                )

            scope = Location.organisation_id == organisation_id
            if filters.real_only:
                scope = and_(
                    scope,
                    select(GeoFixtureSite.id)
                    .where(
                        GeoFixtureSite.id == Location.geo_fixture_site_id,
                        GeoFixtureSite.id.startswith(REAL_PIN_PREFIX),
                        canonical_location_matches(),
                    )
                    .exists(),
                )
            total = session.scalar(
                select(func.count()).select_from(Location).where(scope)
            )
            rows = session.execute(
                select(Location.id, Location.label)
                .where(scope)
                .order_by(Location.created_at.desc(), Location.id.desc())
                .limit(filters.limit)
                .offset(filters.offset)
            )
            return LocationPage(
                items=[
                    LocationSummary(id=location_id, label=label)
                    for location_id, label in rows
                ],
                limit=filters.limit,
                offset=filters.offset,
                total=total,
            )

    def create_location(self, actor_id: str, data: LocationCreate) -> LocationView:
        with self.database.sessions.begin() as session:
            actor = active_actor(session, actor_id, lock=True)
            organisation = scoped_organisation(
                session, actor, str(data.organisation_id), write=True
            )
            require_location_writable(organisation)
            row = Location(
                organisation_id=organisation.id,
                **data.model_dump(
                    exclude={"organisation_id", "fixture", "publish_coarse_area"}
                ),
            )
            if data.fixture is not None:
                site = resolve_location(session, organisation.id, data.fixture)
                if (row.address_private, row.latitude, row.longitude) != (
                    site.address_private,
                    site.latitude,
                    site.longitude,
                ):
                    raise invalid_geography()
                assign_fixture(row, site)
            set_area_publication(row, actor.role, data.publish_coarse_area)
            session.add(row)
            session.flush()
            return location_view(row)

    def get_location(self, actor_id: str, location_id: UUID) -> LocationView:
        with self.database.sessions() as session:
            actor = active_actor(session, actor_id)
            row = self._scoped_location(session, actor, location_id)
            return location_view(row)

    def get_location_geography(
        self, actor_id: str, location_id: UUID
    ) -> OwnedLocationGeography:
        with self.database.sessions() as session:
            row = self._scoped_location(
                session, active_actor(session, actor_id), location_id
            )
            primary = session.get(OrganisationPrimaryLocation, row.organisation_id)
            site = (
                session.get(GeoFixtureSite, row.geo_fixture_site_id)
                if row.geo_fixture_site_id
                else None
            )
            area = session.get(GeoArea, site.area_id) if site else None
            return OwnedLocationGeography(
                fixture=location_assignment(area, site) if area and site else None,
                publish_coarse_area=row.publish_coarse_area,
                is_primary=primary is not None and primary.location_id == row.id,
            )

    def update_location(
        self, actor_id: str, location_id: UUID, data: LocationPatch
    ) -> LocationView:
        with self.database.sessions.begin() as session:
            actor = active_actor(session, actor_id, lock=True)
            row = self._scoped_location(session, actor, location_id, write=True)
            edits = data.model_dump(
                exclude_unset=True, exclude={"fixture", "publish_coarse_area"}
            )
            canonical_fields = {"address_private", "latitude", "longitude"}
            if (
                any(getattr(row, field) != value for field, value in edits.items())
                or data.fixture is not None
            ) and published_pickup_location(session, row.id):
                raise AuthError(
                    409,
                    "PICKUP_LOCATION_IMMUTABLE",
                    "A published donation uses this location. Change your saved location from Profile.",
                )
            if data.fixture is not None:
                site = resolve_location(session, row.organisation_id, data.fixture)
                primary = session.get(OrganisationPrimaryLocation, row.organisation_id)
                if (
                    primary is not None
                    and primary.location_id == row.id
                    and not matches_fixture(row, site)
                ):
                    raise AuthError(
                        409,
                        "PRIMARY_LOCATION_REVIEW_REQUIRED",
                        "Open Location in your profile to change it.",
                    )
                if any(
                    edits[field] != getattr(site, field)
                    for field in edits.keys() & canonical_fields
                ):
                    raise invalid_geography()
                if row.publish_coarse_area and row.geo_fixture_site_id != site.id:
                    previous_site = session.get(GeoFixtureSite, row.geo_fixture_site_id)
                    if previous_site is None or previous_site.area_id != site.area_id:
                        row.publish_coarse_area = False
                previous_site_id = row.geo_fixture_site_id
                assign_fixture(row, site)
                if previous_site_id != site.id:
                    discard_unused_pin(session, previous_site_id)
            elif (
                row.geo_fixture_site_id is not None and edits.keys() & canonical_fields
            ):
                raise invalid_geography()
            if data.publish_coarse_area is not None:
                set_area_publication(row, actor.role, data.publish_coarse_area)
            for field, value in edits.items():
                setattr(row, field, value)
            return location_view(row)

    @staticmethod
    def _scoped_location(
        session: Session, actor: User, location_id: UUID, *, write: bool = False
    ) -> Location:
        organisation_id = session.scalar(
            select(Location.organisation_id).where(Location.id == str(location_id))
        )
        if organisation_id is None:
            raise not_found()
        organisation = scoped_organisation(session, actor, organisation_id, write=write)
        if write:
            require_location_writable(organisation)
        row = session.get(Location, str(location_id), with_for_update=write)
        if row is None or row.organisation_id != organisation.id:
            raise not_found()
        return row
