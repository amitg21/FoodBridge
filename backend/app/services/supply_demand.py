from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.auth_security import AuthError
from app.models import AuditLog, IdempotencyKey
from app.models.identity import IdentityRecord, UpdatedRecord
from app.schemas.supply_demand import SUPPLY_DEMAND_AUDIT

REPLAY_WINDOW = timedelta(hours=24)


def key_conflict() -> AuthError:
    return AuthError(
        409,
        "IDEMPOTENCY_CONFLICT",
        "The idempotency key was used for a different request.",
    )


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def stamp_update(row: UpdatedRecord, now: datetime) -> None:
    row.updated_at = now
    # At equal clock ticks the ORM would otherwise use the database onupdate default.
    flag_modified(row, "updated_at")


def saved_key(
    session: Session, actor_id: str, operation: str, key_digest: bytes
) -> IdempotencyKey | None:
    # The caller holds the actor lock before reading or writing this key.
    return session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.user_id == actor_id,
            IdempotencyKey.operation == operation,
            IdempotencyKey.key == key_digest,
        )
    )


def write_audit(
    session: Session,
    action: str,
    actor_id: str,
    org_id: str,
    entity_id: str,
    now: datetime,
    **metadata: object,
) -> AuditLog:
    event = SUPPLY_DEMAND_AUDIT.validate_python(
        {
            "action": action,
            "actor_user_id": actor_id,
            "entity_id": entity_id,
            "sanitized_metadata": {"organisation_id": org_id, **metadata},
        }
    )
    row = AuditLog(**event.log_fields(), created_at=now)
    session.add(row)
    return row


def remember(
    session: Session,
    saved: IdempotencyKey | None,
    actor_id: str,
    operation: str,
    key_digest: bytes,
    fingerprint: bytes,
    result: IdentityRecord,
    now: datetime,
    *,
    retain_until: datetime | None = None,
) -> None:
    session.flush()
    if saved is None:
        saved = IdempotencyKey(
            user_id=actor_id, operation=operation, key=key_digest, created_at=now
        )
        session.add(saved)
    saved.request_digest = fingerprint
    saved.safe_result_reference = result.id
    saved.expires_at = max(now + REPLAY_WINDOW, retain_until or now)
