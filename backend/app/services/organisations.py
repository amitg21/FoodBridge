from datetime import UTC, timedelta
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth_security import AuthError, invalid_auth, utc_now
from app.core.database import Database
from app.models import (
    AuditLog,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
    User,
)
from app.schemas.organisations import (
    LocationCreate,
    LocationFilters,
    LocationPage,
    LocationPatch,
    LocationSummary,
    LocationView,
    OrganisationCreate,
    OrganisationPatch,
    OrganisationView,
    OwnOrganisationView,
    VerificationRequest,
    VerificationResult,
)

VERIFICATION_OPERATION = "organisation.verify"
VERIFICATION_TRANSITIONS = {
    ("PENDING", "APPROVE"): "VERIFIED",
    ("PENDING", "REJECT"): "REJECTED",
    ("VERIFIED", "SUSPEND"): "SUSPENDED",
    ("REJECTED", "APPROVE"): "VERIFIED",
    ("SUSPENDED", "APPROVE"): "VERIFIED",
}
VERIFICATION_EVENT = "ORGANISATION_VERIFICATION"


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
            target = VERIFICATION_TRANSITIONS.get((previous, data.action))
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

            now = utc_now()
            row.verification_status = target
            row.verification_version += 1
            row.verified_by = actor.id
            row.verified_at = now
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
                **data.model_dump(exclude={"organisation_id"}),
            )
            session.add(row)
            session.flush()
            return location_view(row)

    def get_location(self, actor_id: str, location_id: UUID) -> LocationView:
        with self.database.sessions() as session:
            actor = active_actor(session, actor_id)
            row = self._scoped_location(session, actor, location_id)
            return location_view(row)

    def update_location(
        self, actor_id: str, location_id: UUID, data: LocationPatch
    ) -> LocationView:
        with self.database.sessions.begin() as session:
            actor = active_actor(session, actor_id, lock=True)
            row = self._scoped_location(session, actor, location_id, write=True)
            for field, value in data.model_dump(exclude_unset=True).items():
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
