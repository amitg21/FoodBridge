import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from json import dumps
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth_security import AuthError, utc_now
from app.core.database import Database
from app.models import (
    AuditLog,
    FoodRequest,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
)
from app.schemas.food_requests import (
    FoodRequestCancelled,
    FoodRequestCreated,
    FoodRequestDetail,
    FoodRequestFilters,
    FoodRequestPage,
    FoodRequestPatch,
)
from app.schemas.supply_demand import SUPPLY_DEMAND_AUDIT, FoodRequestCreate
from app.services.organisations import active_actor, forbidden, not_found
from app.services.supply_demand import (
    as_utc,
    key_conflict,
    remember,
    saved_key,
    stamp_update,
    write_audit,
)

CREATE = "food_request.create"
CANCEL = "food_request.cancel"
CREATE_EVENT = "FOOD_REQUEST_CREATED"
CANCEL_EVENT = "FOOD_REQUEST_CANCELLED"
CODE_ARRAYS = ("accepted_categories", "supported_storage", "excluded_allergens")
SLOT_KEY = re.compile(
    r"\bfor key ['\x60](?:(?:\w+\.)?food_requests\.)?uq_food_requests_open_slot['\x60]$"
)


def invalid_input() -> AuthError:
    return AuthError(422, "INVALID_INPUT", "Invalid request input.")


def unavailable() -> AuthError:
    return AuthError(
        503, "DEPENDENCY_UNAVAILABLE", "Food request service is unavailable."
    )


def state_conflict() -> AuthError:
    return AuthError(
        409,
        "REQUEST_STATE_CONFLICT",
        "The food request cannot be changed in its current state.",
    )


def slot_conflict() -> AuthError:
    return AuthError(
        409,
        "OPEN_REQUEST_CONFLICT",
        "The organisation already has an open request at this location.",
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
    if actor.role != "RECIPIENT":
        raise forbidden()
    membership = membership_for(session, actor_id)
    if membership is None:
        return False, None
    organisation = session.get(Organisation, membership.organisation_id)
    if organisation is None or organisation.type != "RECIPIENT":
        return False, None
    return False, organisation.id


def scoped_request(org_id: str, target: str):
    return select(FoodRequest).where(
        FoodRequest.id == target, FoodRequest.recipient_org_id == org_id
    )


def scoped_location_id(session: Session, org_id: str, target: str) -> str | None:
    # This probe discovers which location to lock. It follows the organisation lock
    # and never substitutes for the current locked request read before mutation.
    return session.scalar(
        scoped_request(org_id, target).with_only_columns(FoodRequest.location_id)
    )


def write_scope(
    session: Session, actor_id: str, target: str | None = None
) -> tuple[str, str | None]:
    actor = active_actor(session, actor_id, lock=True)
    if actor.role != "RECIPIENT":
        raise forbidden()
    membership = membership_for(session, actor_id, lock=True)
    if membership is None:
        raise forbidden() if target is None else not_found()
    organisation = session.get(
        Organisation, membership.organisation_id, with_for_update=True
    )
    if organisation is None or organisation.type != "RECIPIENT":
        raise forbidden() if target is None else not_found()
    location_id = (
        scoped_location_id(session, organisation.id, target)
        if target is not None
        else None
    )
    if target is not None and location_id is None:
        raise not_found()
    if membership.membership_role != "OWNER":
        raise forbidden()
    if organisation.verification_status != "VERIFIED":
        raise AuthError(
            409,
            "ORGANISATION_STATE_CONFLICT",
            "The recipient organisation must be verified.",
        )
    return organisation.id, location_id


def lock_owned_locations(session: Session, org_id: str, *locations: str) -> set[str]:
    owned = set()
    for location_id in sorted(set(locations)):
        row = session.get(Location, location_id, with_for_update=True)
        if row is not None and row.organisation_id == org_id:
            owned.add(location_id)
    return owned


def lock_request(
    session: Session, org_id: str, target: str, location_id: str
) -> FoodRequest:
    row = session.scalar(scoped_request(org_id, target).with_for_update())
    if row is None:
        raise not_found()
    if row.location_id != location_id:
        raise state_conflict()
    return row


def require_free_slot(
    session: Session, org_id: str, location_id: str, *, except_id: str | None = None
) -> None:
    query = select(FoodRequest.id).where(
        FoodRequest.recipient_org_id == org_id,
        FoodRequest.location_id == location_id,
        FoodRequest.open_slot == 1,
    )
    if except_id is not None:
        query = query.where(FoodRequest.id != except_id)
    if session.scalar(query.with_for_update()) is not None:
        raise slot_conflict()


def is_slot_violation(error: IntegrityError) -> bool:
    args = error.orig.args
    return len(args) >= 2 and args[0] == 1062 and bool(SLOT_KEY.search(str(args[1])))


def require_future_end(values: dict, now: datetime) -> None:
    if values["availability_end"] <= now:
        raise invalid_input()


def require_editable(row: FoodRequest, now: datetime) -> None:
    if row.lifecycle != "OPEN" or row.availability_end <= now:
        raise state_conflict()
    if row.reserved_servings or row.completed_servings:
        raise AuthError(
            409,
            "REQUEST_QUANTITY_CONFLICT",
            "The food request has reserved or completed servings.",
        )


def canonical_values(data: FoodRequestCreate) -> dict:
    values = data.model_dump()
    values["location_id"] = str(data.location_id)
    for key in CODE_ARRAYS:
        values[key] = sorted(values[key])
    for key in ("availability_start", "availability_end"):
        values[key] = values[key].replace(tzinfo=None)
    # FoodRequestCreate has already bounded both the magnitude and the exponent.
    values["max_distance_km"] = data.max_distance_km.quantize(Decimal("0.001"))
    return values


def row_inputs(row: FoodRequest) -> dict:
    fields = {name: getattr(row, name) for name in FoodRequestCreate.model_fields}
    fields["availability_start"] = as_utc(row.availability_start)
    fields["availability_end"] = as_utc(row.availability_end)
    return fields


def merged_changes(row: FoodRequest, patch: FoodRequestPatch, now: datetime) -> dict:
    existing = row_inputs(row)
    try:
        merged = FoodRequestCreate.model_validate(
            existing | patch.model_dump(exclude_unset=True)
        )
    except ValidationError:
        raise invalid_input() from None
    values = canonical_values(merged)
    require_future_end(values, now)
    original = canonical_values(FoodRequestCreate.model_validate(existing))
    return {key: value for key, value in values.items() if value != original[key]}


def detail(row: FoodRequest, now: datetime) -> FoodRequestDetail:
    values = row_inputs(row)
    for key in CODE_ARRAYS:
        values[key] = sorted(values[key])
    return FoodRequestDetail(
        **values,
        id=row.id,
        recipient_org_id=row.recipient_org_id,
        lifecycle=row.lifecycle,
        reserved_servings=row.reserved_servings,
        completed_servings=row.completed_servings,
        remaining_capacity_servings=(
            min(row.requested_servings, row.capacity_servings)
            - row.reserved_servings
            - row.completed_servings
        ),
        availability_not_started=now < row.availability_start,
        availability_elapsed=now >= row.availability_end,
        created_at=as_utc(row.created_at),
        updated_at=as_utc(row.updated_at),
    )


def request_digest(org_id: str, data: FoodRequestCreate | str) -> bytes:
    if isinstance(data, FoodRequestCreate):
        values = canonical_values(data)
        for key in ("availability_start", "availability_end"):
            values[key] = as_utc(values[key]).isoformat()
        values["max_distance_km"] = format(values["max_distance_km"], "f")
    else:
        values = {"request_id": data}
    return sha256(
        dumps(
            {"organisation_id": org_id, "payload": values},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).digest()


def receipt_event(
    event: AuditLog | None,
    saved: IdempotencyKey,
    actor_id: str,
    org_id: str,
    action: str,
) -> AuditLog:
    expected = {"organisation_id", "to_lifecycle"}
    if action == CANCEL_EVENT:
        expected |= {"from_lifecycle", "reason_code"}
    if (
        event is None
        or event.id != saved.safe_result_reference
        or event.actor_user_id != actor_id
        or event.action != action
        or event.entity_type != "food_request"
        or not isinstance(event.sanitized_metadata, dict)
        or event.sanitized_metadata.keys() != expected
    ):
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


class FoodRequestService:
    def __init__(
        self, database: Database, clock: Callable[[], datetime] = utc_now
    ) -> None:
        self.database = database
        self.clock = clock

    def _now(self) -> datetime:
        return as_utc(self.clock()).replace(tzinfo=None)

    @contextmanager
    def _write(self) -> Iterator[Session]:
        try:
            with self.database.sessions.begin() as session:
                yield session
        except IntegrityError as error:
            if is_slot_violation(error):
                raise slot_conflict() from None
            raise

    def list(self, actor_id: str, filters: FoodRequestFilters) -> FoodRequestPage:
        with self.database.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            administrator, org_id = read_scope(session, actor_id)
            pagination = {"limit": filters.limit, "offset": filters.offset}
            if not administrator and org_id is None:
                return FoodRequestPage(items=[], total=0, **pagination)
            scope = [] if administrator else [FoodRequest.recipient_org_id == org_id]
            if filters.lifecycle is not None:
                scope.append(FoodRequest.lifecycle == filters.lifecycle)
            if filters.urgency is not None:
                scope.append(FoodRequest.urgency == filters.urgency)
            total = session.scalar(
                select(func.count()).select_from(FoodRequest).where(*scope)
            )
            rows = session.scalars(
                select(FoodRequest)
                .where(*scope)
                .order_by(FoodRequest.created_at.desc(), FoodRequest.id.desc())
                .limit(filters.limit)
                .offset(filters.offset)
            ).all()
            now = self._now()
            return FoodRequestPage(
                items=[detail(row, now) for row in rows], total=total, **pagination
            )

    def get(self, actor_id: str, request_id: UUID) -> FoodRequestDetail:
        with self.database.sessions() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            administrator, org_id = read_scope(session, actor_id)
            query = select(FoodRequest).where(FoodRequest.id == str(request_id))
            if not administrator:
                query = query.where(FoodRequest.recipient_org_id == org_id)
            row = session.scalar(query)
            if row is None:
                raise not_found()
            return detail(row, self._now())

    def create(
        self, actor_id: str, key: str, data: FoodRequestCreate
    ) -> tuple[FoodRequestCreated, bool]:
        with self._write() as session:
            org_id, _ = write_scope(session, actor_id)
            key_digest = sha256(key.encode("ascii")).digest()
            fingerprint = request_digest(org_id, data)
            saved = saved_key(session, actor_id, CREATE, key_digest)
            candidate = saved is not None and saved.expires_at > self._now()
            event = (
                session.get(AuditLog, saved.safe_result_reference)
                if candidate
                else None
            )
            location_id = str(data.location_id)
            replay_location = (
                scoped_location_id(session, org_id, event.entity_id)
                if event is not None and saved.request_digest == fingerprint
                else None
            )
            # Lock the union once, so expiry while waiting cannot force a reverse
            # lock acquisition. Only the applicable branch checks location ownership.
            owned = lock_owned_locations(
                session, org_id, location_id, replay_location or location_id
            )
            replay_row = (
                session.scalar(
                    scoped_request(org_id, event.entity_id).with_for_update()
                )
                if replay_location in owned
                else None
            )
            now = self._now()
            if candidate and saved.expires_at > now:
                event = receipt_event(event, saved, actor_id, org_id, CREATE_EVENT)
                if saved.request_digest != fingerprint:
                    if location_id not in owned:
                        raise not_found()
                    raise key_conflict()
                if replay_location is not None and replay_location not in owned:
                    raise not_found()
                if (
                    replay_row is None
                    or replay_row.location_id != replay_location
                    or replay_row.created_at != event.created_at
                ):
                    raise unavailable()
                return FoodRequestCreated(
                    id=replay_row.id, created_at=as_utc(event.created_at)
                ), True

            if location_id not in owned:
                raise not_found()
            values = canonical_values(data)
            require_future_end(values, now)
            require_free_slot(session, org_id, location_id)
            now = self._now()
            require_future_end(values, now)
            row = FoodRequest(
                **values,
                recipient_org_id=org_id,
                lifecycle="OPEN",
                reserved_servings=0,
                completed_servings=0,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            event = write_audit(session, CREATE_EVENT, actor_id, org_id, row.id, now)
            remember(
                session, saved, actor_id, CREATE, key_digest, fingerprint, event, now
            )
            return FoodRequestCreated(id=row.id, created_at=as_utc(now)), False

    def update(
        self, actor_id: str, request_id: UUID, patch: FoodRequestPatch
    ) -> FoodRequestDetail:
        with self._write() as session:
            target = str(request_id)
            org_id, location_id = write_scope(session, actor_id, target)
            proposed = (
                str(patch.location_id) if patch.location_id is not None else location_id
            )
            locations = {location_id, proposed}
            if lock_owned_locations(session, org_id, *locations) != locations:
                raise not_found()
            row = lock_request(session, org_id, target, location_id)
            now = self._now()
            require_editable(row, now)
            changes = merged_changes(row, patch, now)
            if "location_id" in changes:
                require_free_slot(session, org_id, proposed, except_id=target)
                now = self._now()
                require_editable(row, now)
                if changes.get("availability_end", row.availability_end) <= now:
                    raise invalid_input()
            if changes:
                for field, value in changes.items():
                    setattr(row, field, value)
                stamp_update(row, now)
                write_audit(
                    session,
                    "FOOD_REQUEST_UPDATED",
                    actor_id,
                    org_id,
                    target,
                    now,
                    changed_fields=sorted(changes),
                )
                session.flush()
            return detail(row, now)

    def cancel(
        self, actor_id: str, request_id: UUID, key: str
    ) -> tuple[FoodRequestCancelled, bool]:
        with self._write() as session:
            target = str(request_id)
            org_id, location_id = write_scope(session, actor_id, target)
            if location_id not in lock_owned_locations(session, org_id, location_id):
                raise not_found()
            row = lock_request(session, org_id, target, location_id)
            key_digest = sha256(key.encode("ascii")).digest()
            fingerprint = request_digest(org_id, target)
            saved = saved_key(session, actor_id, CANCEL, key_digest)
            now = self._now()
            if saved is not None and saved.expires_at > now:
                event = receipt_event(
                    session.get(AuditLog, saved.safe_result_reference),
                    saved,
                    actor_id,
                    org_id,
                    CANCEL_EVENT,
                )
                if saved.request_digest != fingerprint:
                    raise key_conflict()
                if (
                    event.entity_id != target
                    or event.created_at != row.updated_at
                    or row.lifecycle != "CANCELLED"
                ):
                    raise unavailable()
                return FoodRequestCancelled(
                    id=request_id, cancelled_at=as_utc(event.created_at)
                ), True

            require_editable(row, now)
            row.lifecycle = "CANCELLED"
            stamp_update(row, now)
            event = write_audit(
                session,
                CANCEL_EVENT,
                actor_id,
                org_id,
                target,
                now,
                from_lifecycle="OPEN",
            )
            remember(
                session, saved, actor_id, CANCEL, key_digest, fingerprint, event, now
            )
            return FoodRequestCancelled(id=request_id, cancelled_at=as_utc(now)), False
