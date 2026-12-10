from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest, digest
from math import ceil
from secrets import randbelow
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth_security import AuthError, utc_now
from app.core.database import Database
from app.models import (
    AuditLog,
    Donation,
    Organisation,
    Reservation,
    ReservationOtpAttempt,
    ReservationOtpIssuance,
)
from app.schemas.reservation_otp import (
    IssueReservationOtp,
    ReservationCompleted,
    ReservationOtpIssued,
    ReservationOtpStatus,
    VerifyReservationOtp,
)
from app.services.organisations import active_actor, forbidden, not_found
from app.services.reservation_expiry import (
    outstanding_issuance,
    release_servings,
    reservation_event,
    reservation_unavailable,
)
from app.services.reservations import (
    conflict,
    fingerprint,
    lock_target,
    pickup_row,
    require_scope,
    reserve_state_conflict,
    scoped_donor_pickup,
    scoped_pickup_donation,
)
from app.services.supply_demand import (
    as_utc,
    key_conflict,
    remember,
    saved_key,
    stamp_update,
)

ISSUE = "reservation.otp.issue"
VERIFY = "reservation.otp.verify"
COMPLETED = "RESERVATION_COMPLETED"
VALIDITY = timedelta(minutes=5)
WINDOW = timedelta(minutes=15)


@dataclass(frozen=True)
class Handover:
    reservation: Reservation
    donation: Donation
    donor: Organisation
    recipient: Organisation
    now: datetime

    def require_active(self) -> None:
        row = self.reservation
        if (
            row.status != "ACTIVE"
            or self.donation.lifecycle != "OPEN"
            or not row.created_at
            <= self.now
            < min(row.expires_at, self.donation.collection_deadline)
        ):
            raise reserve_state_conflict()

    def state(self, issuance: ReservationOtpIssuance | None):
        if issuance is None:
            return "NOT_ISSUED"
        if (
            issuance.donor_version != self.donor.verification_version
            or issuance.recipient_version != self.recipient.verification_version
        ):
            return "INVALIDATED"
        if self.now >= issuance.expires_at:
            return "EXPIRED"
        return "CURRENT"


def budget_until(
    session: Session, target: str, now: datetime, *, issues: bool
) -> datetime | None:
    record = ReservationOtpIssuance if issues else ReservationOtpAttempt
    limit = 3 if issues else 5
    query = select(record.created_at).where(
        record.reservation_id == target,
        record.created_at > now - WINDOW,
        record.created_at <= now,
    )
    if not issues:
        query = query.where(ReservationOtpAttempt.outcome == "MISMATCH")
    events = session.scalars(
        query.order_by(record.created_at.desc(), record.id.desc()).limit(limit)
    ).all()
    return events[-1] + WINDOW if len(events) == limit else None


def rate_error(until: datetime, now: datetime, *, issues: bool) -> AuthError:
    return AuthError(
        429,
        "OTP_ISSUE_LIMIT" if issues else "OTP_ATTEMPT_LIMIT",
        "Wait before generating another code."
        if issues
        else "Wait before trying another code.",
        retry_after=max(1, ceil((until - now).total_seconds())),
    )


def wrong_code() -> AuthError:
    return AuthError(422, "OTP_INVALID", "The pickup code is incorrect.")


def issued_receipt(
    issuance: ReservationOtpIssuance, code: str | None
) -> ReservationOtpIssued:
    return ReservationOtpIssued(
        id=issuance.reservation_id,
        issuance_id=issuance.id,
        issued_at=as_utc(issuance.created_at),
        expires_at=as_utc(issuance.expires_at),
        code=code,
    )


class ReservationOtpService:
    def __init__(
        self,
        database: Database,
        key: bytes | None,
        *,
        demo_mode: bool = False,
        clock: Callable[[], datetime] = utc_now,
    ):
        self.database = database
        self.key = key
        self.demo_mode = demo_mode
        self.clock = clock

    def _lock(
        self, session: Session, actor_id: str, pickup_id: UUID, role: str | None = None
    ) -> Handover:
        session.connection(execution_options={"isolation_level": "READ COMMITTED"})
        role = role or active_actor(session, actor_id, lock=True).role
        if role not in {"DONOR", "RECIPIENT"}:
            raise forbidden()
        org_id = require_scope(session, actor_id, role, lock=True, owner=True)
        target = str(pickup_id)
        if role == "DONOR":
            donation_id, recipient_id = scoped_donor_pickup(session, org_id, target)
        else:
            donation_id, recipient_id = (
                scoped_pickup_donation(session, org_id, target),
                org_id,
            )
        donation, recipient, donor, _ = lock_target(session, donation_id, recipient_id)
        if role == "DONOR" and donor.id != org_id:
            raise not_found()
        row = pickup_row(session, target, recipient_id, donation_id)
        if (
            donor.verification_status != "VERIFIED"
            or recipient.verification_status != "VERIFIED"
        ):
            raise conflict(
                "ORGANISATION_STATE_CONFLICT", "Both organisations must be verified."
            )
        if self.key is None:
            raise reservation_unavailable()
        return Handover(
            row, donation, donor, recipient, as_utc(self.clock()).replace(tzinfo=None)
        )

    def _mac(self, domain: str, *parts: str) -> bytes:
        if self.key is None:
            raise reservation_unavailable()
        return digest(
            self.key,
            "|".join(("foodbridge-pickup-v1", domain, *parts)).encode("ascii"),
            "sha256",
        )

    def _require_demo(self) -> None:
        if not self.demo_mode:
            raise not_found()

    def status(self, actor_id: str, pickup_id: UUID) -> ReservationOtpStatus:
        self._require_demo()
        with self.database.sessions.begin() as session:
            handover = self._lock(session, actor_id, pickup_id)
            handover.require_active()
            target, now = handover.reservation.id, handover.now
            current = outstanding_issuance(session, target)
            issue_limit = budget_until(session, target, now, issues=True)
            attempt_limit = budget_until(session, target, now, issues=False)
            return ReservationOtpStatus(
                id=target,
                state=handover.state(current),
                issuance_id=current.id if current else None,
                issued_at=as_utc(current.created_at) if current else None,
                expires_at=as_utc(current.expires_at) if current else None,
                issue_limit_until=as_utc(issue_limit) if issue_limit else None,
                attempt_limit_until=as_utc(attempt_limit) if attempt_limit else None,
                server_time=as_utc(now),
            )

    def issue(
        self, actor_id: str, pickup_id: UUID, body: IssueReservationOtp, key: str
    ) -> tuple[ReservationOtpIssued, bool]:
        self._require_demo()
        with self.database.sessions.begin() as session:
            handover = self._lock(session, actor_id, pickup_id, "DONOR")
            handover.require_active()
            row, now = handover.reservation, handover.now
            expected = (
                str(body.expected_issuance_id) if body.expected_issuance_id else None
            )
            key_digest = sha256(key.encode("ascii")).digest()
            request_digest = fingerprint(
                handover.donor.id, row.id + ":" + (expected or "")
            )
            saved = saved_key(session, actor_id, ISSUE, key_digest)
            if saved is not None and now < saved.expires_at:
                if saved.request_digest != request_digest:
                    raise key_conflict()
                prior = session.get(ReservationOtpIssuance, saved.safe_result_reference)
                if (
                    prior is None
                    or prior.reservation_id != row.id
                    or prior.issuer_user_id != actor_id
                ):
                    raise reservation_unavailable()
                return issued_receipt(prior, None), True
            current = outstanding_issuance(session, row.id)
            if expected != (current.id if current else None):
                raise conflict(
                    "OTP_STALE", "The pickup code changed. Refresh the pickup."
                )
            issue_until = budget_until(session, row.id, now, issues=True)
            attempt_until = budget_until(session, row.id, now, issues=False)
            if attempt_until and (not issue_until or attempt_until >= issue_until):
                raise rate_error(attempt_until, now, issues=False)
            if issue_until:
                raise rate_error(issue_until, now, issues=True)
            for _ in range(32):
                code = f"{randbelow(1_000_000):06d}"
                tag = self._mac("repeat", row.id, code)
                if (
                    session.scalar(
                        select(ReservationOtpIssuance.id).where(
                            ReservationOtpIssuance.reservation_id == row.id,
                            ReservationOtpIssuance.repeat_tag == tag,
                        )
                    )
                    is None
                ):
                    break
            else:
                raise reservation_unavailable()
            if current is not None:
                current.invalidated_at = now
                session.flush()
            issuance_id = str(uuid4())
            issuance = ReservationOtpIssuance(
                id=issuance_id,
                reservation_id=row.id,
                issuer_user_id=actor_id,
                donor_version=handover.donor.verification_version,
                recipient_version=handover.recipient.verification_version,
                code_digest=self._mac("code", row.id, issuance_id, code),
                repeat_tag=tag,
                created_at=now,
                expires_at=min(
                    now + VALIDITY,
                    row.expires_at,
                    handover.donation.collection_deadline,
                ),
            )
            session.add(issuance)
            remember(
                session,
                saved,
                actor_id,
                ISSUE,
                key_digest,
                request_digest,
                issuance,
                now,
            )
            return issued_receipt(issuance, code), False

    def verify(
        self, actor_id: str, pickup_id: UUID, body: VerifyReservationOtp, key: str
    ) -> tuple[ReservationCompleted | AuthError, bool]:
        self._require_demo()
        with self.database.sessions.begin() as session:
            handover = self._lock(session, actor_id, pickup_id, "RECIPIENT")
            row, now = handover.reservation, handover.now
            code, issuance_id = body.code.get_secret_value(), str(body.issuance_id)
            key_digest = sha256(key.encode("ascii")).digest()
            request_digest = self._mac(
                "verify-request", handover.recipient.id, row.id, issuance_id, code
            )
            saved = saved_key(session, actor_id, VERIFY, key_digest)
            if saved is not None and now < saved.expires_at:
                if not compare_digest(saved.request_digest, request_digest):
                    raise key_conflict()
                return self._replay(
                    session,
                    handover,
                    actor_id,
                    issuance_id,
                    saved.safe_result_reference,
                ), True
            handover.require_active()
            current = outstanding_issuance(session, row.id)
            if (
                current is None
                or current.id != issuance_id
                or handover.state(current) == "INVALIDATED"
            ):
                raise conflict(
                    "OTP_STALE", "The pickup code changed. Refresh the pickup."
                )
            if handover.state(current) == "EXPIRED":
                raise conflict(
                    "OTP_EXPIRED", "This code has expired. Ask the donor for a new one."
                )
            locked_until = budget_until(session, row.id, now, issues=False)
            if locked_until:
                raise rate_error(locked_until, now, issues=False)
            attempt = ReservationOtpAttempt(
                reservation_id=row.id,
                issuance_id=issuance_id,
                verifier_user_id=actor_id,
                created_at=now,
                outcome="MISMATCH",
            )
            if compare_digest(
                current.code_digest, self._mac("code", row.id, issuance_id, code)
            ):
                donation = handover.donation
                if (
                    donation.completed_servings + donation.reserved_servings
                    > donation.total_servings
                ):
                    raise reservation_unavailable()
                release_servings(donation, row.servings, now)
                donation.completed_servings += row.servings
                row.status, row.ended_at = "COMPLETED", now
                stamp_update(row, now)
                current.consumed_at = now
                event = reservation_event(session, row, COMPLETED, now, actor_id)
                session.flush()
                attempt.outcome, attempt.audit_event_id = "COMPLETED", event.id
            session.add(attempt)
            remember(
                session,
                saved,
                actor_id,
                VERIFY,
                key_digest,
                request_digest,
                attempt,
                now,
            )
            if attempt.outcome == "MISMATCH":
                # Return the failure through the transaction boundary so the attempt commits.
                return wrong_code(), False
            return ReservationCompleted(id=row.id, completed_at=as_utc(now)), False

    def _replay(
        self,
        session: Session,
        handover: Handover,
        actor: str,
        issuance_id: str,
        reference: str,
    ) -> ReservationCompleted | AuthError:
        row = handover.reservation
        attempt = session.get(ReservationOtpAttempt, reference)
        if attempt is None or (
            attempt.reservation_id,
            attempt.issuance_id,
            attempt.verifier_user_id,
        ) != (row.id, issuance_id, actor):
            raise reservation_unavailable()
        if attempt.outcome == "MISMATCH":
            return wrong_code()
        event = (
            session.get(AuditLog, attempt.audit_event_id)
            if attempt.audit_event_id
            else None
        )
        issuance = session.get(ReservationOtpIssuance, issuance_id)
        if (
            attempt.outcome != "COMPLETED"
            or event is None
            or issuance is None
            or row.status != "COMPLETED"
            or not row.ended_at
            == event.created_at
            == attempt.created_at
            == issuance.consumed_at
            or event.action != COMPLETED
            or event.actor_user_id != actor
            or event.entity_id != row.id
            or event.entity_type != "reservation"
            or event.sanitized_metadata
            != {"organisation_id": row.recipient_org_id, "donation_id": row.donation_id}
        ):
            raise reservation_unavailable()
        return ReservationCompleted(id=row.id, completed_at=as_utc(event.created_at))
