from asyncio import Event, to_thread, wait_for
from logging import getLogger
from threading import Lock
from time import monotonic

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import aliased

from app.core.auth_security import AuthError, utc_now
from app.core.database import Database
from app.models import IdempotencyKey, RefreshSession
from app.services.reservation_expiry import sweep_expired

logger = getLogger(__name__)
BATCH_SIZE = 100


class RequestMaintenance:
    """Run cleanup after authenticated activity while allowing idle services to sleep."""

    def __init__(self, database: Database) -> None:
        self.database = database
        self._lock = Lock()
        self._next_run = 0.0

    def run_if_due(self) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            if monotonic() >= self._next_run:
                run_maintenance(self.database)
                self._next_run = monotonic() + 60
        finally:
            self._lock.release()


def prune_expired_credentials(database: Database) -> None:
    now = utc_now()
    with database.sessions.begin() as session:
        expired_keys = session.scalars(
            select(IdempotencyKey.id)
            .where(IdempotencyKey.expires_at <= now)
            .order_by(IdempotencyKey.expires_at, IdempotencyKey.id)
            .limit(BATCH_SIZE)
        ).all()
        if expired_keys:
            session.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.id.in_(expired_keys),
                    IdempotencyKey.expires_at <= now,
                )
            )

    with database.sessions.begin() as session:
        child = aliased(RefreshSession)
        # Delete from the end of expired chains so the predecessor FK stays valid.
        leaves = session.scalars(
            select(RefreshSession.id)
            .where(
                RefreshSession.expires_at <= now,
                ~select(child.id)
                .where(child.rotated_from == RefreshSession.id)
                .exists(),
            )
            .order_by(RefreshSession.expires_at, RefreshSession.id)
            .limit(BATCH_SIZE)
        ).all()
        if leaves:
            session.execute(
                delete(RefreshSession).where(
                    RefreshSession.id.in_(leaves), RefreshSession.expires_at <= now
                )
            )


async def maintain(database: Database, stop: Event) -> None:
    while not stop.is_set():
        try:
            await wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            await to_thread(run_maintenance, database)


def run_maintenance(database: Database) -> None:
    for operation in (prune_expired_credentials, expire_pickups):
        try:
            operation(database)
        except AuthError, SQLAlchemyError:
            logger.warning(
                "FoodBridge maintenance could not finish %s.", operation.__name__
            )


def expire_pickups(database: Database) -> None:
    now = utc_now()
    for _ in range(10):
        if not sweep_expired(database, now):
            break
