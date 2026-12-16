from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth_security import (
    AuthError,
    AuthLimits,
    Passwords,
    access_identity,
    invalid_auth,
    refresh_digest,
    sign_access,
    utc_now,
)
from app.core.config import AuthSettings
from app.core.database import Database
from app.models import AuditLog, RefreshSession, User
from app.schemas.auth import Account, Credentials, NewAccount, Registration, TokenPair


def account_view(user: User) -> Account:
    return Account(
        id=user.id,
        email=user.email_normalized,
        display_name=user.display_name,
        role=user.role,
    )


def audit(
    session: Session, action: str, user_id: str, refresh_id: str | None = None
) -> None:
    session.add(
        AuditLog(
            actor_user_id=user_id,
            action=action,
            entity_type="refresh_session" if refresh_id is not None else "user",
            entity_id=refresh_id if refresh_id is not None else user_id,
            sanitized_metadata={},
        )
    )


def create_account(
    database: Database, password_hash: str, data: NewAccount, *, role: str, event: str
) -> Account:
    try:
        with database.sessions.begin() as session:
            user = User(
                email_normalized=data.email,
                display_name=data.display_name,
                role=role,
                password_hash=password_hash,
            )
            session.add(user)
            session.flush()
            audit(session, event, user.id)
            return account_view(user)
    except IntegrityError as exc:
        if exc.orig.args[0] == 1062 and "uq_users_email_normalized" in str(exc.orig):
            raise AuthError(
                409,
                "EMAIL_CONFLICT",
                "Registration could not be completed for this email.",
            ) from None
        raise


class AuthService:
    def __init__(self, database: Database, settings: AuthSettings) -> None:
        self.database = database
        self.settings = settings
        self.limits = AuthLimits()
        self.passwords = Passwords(self.limits)

    def register(self, data: Registration, ip: str) -> Account:
        self.limits.allow("register", ip, 8)
        return create_account(
            self.database,
            self.passwords.hash(data.password),
            data,
            role=data.role,
            event="AUTH_REGISTERED",
        )

    def login(self, data: Credentials, ip: str) -> TokenPair:
        self.limits.allow("login", ip, 30, email=data.email)
        with self.database.sessions() as session:
            candidate = session.execute(
                select(User.id, User.password_hash).where(
                    User.email_normalized == data.email
                )
            ).one_or_none()

        verified = self.passwords.verify(
            data.password, candidate.password_hash if candidate is not None else None
        )
        if candidate is None or not verified:
            raise invalid_auth()

        with self.database.sessions.begin() as session:
            user = session.get(User, candidate.id, with_for_update=True)
            if (
                user is None
                or not user.is_active
                or user.password_hash != candidate.password_hash
            ):
                raise invalid_auth()
            now = utc_now()
            expires_at = now.replace(microsecond=0) + timedelta(
                days=self.settings.refresh_token_days
            )
            return self._issue(session, user.id, now, expires_at, previous=None)

    def refresh(self, token: SecretStr, ip: str) -> TokenPair:
        self.limits.allow("refresh", ip, 120)
        digest = refresh_digest(token)
        with self.database.sessions.begin() as session:
            user = self._lock_owner(session, digest)
            previous = (
                self._session_by_digest(session, user.id, digest)
                if user is not None and user.is_active
                else None
            )
            now = utc_now()
            if previous is not None and previous.expires_at > now:
                if previous.revoked_at is None:
                    previous.revoked_at = now
                    return self._issue(
                        session, previous.user_id, now, previous.expires_at, previous.id
                    )
                if self._revoke_family(session, previous, now):
                    audit(session, "AUTH_REFRESH_REUSE", previous.user_id, previous.id)

        # Exit the transaction before rejecting so replay revocations and audit events commit.
        raise invalid_auth()

    def logout(self, user_id: str, token: SecretStr, ip: str) -> None:
        self.limits.allow("logout", ip, 120)
        digest = refresh_digest(token)
        with self.database.sessions.begin() as session:
            user = session.get(User, user_id, with_for_update=True)
            if user is None or not user.is_active:
                raise invalid_auth()
            # Filter ownership before taking any session lock.
            owned = session.scalar(
                select(RefreshSession.id).where(
                    RefreshSession.user_id == user_id,
                    RefreshSession.token_digest == digest,
                )
            )
            if owned is None:
                return
            token_session = self._session_by_digest(session, user_id, digest)
            now = utc_now()
            if token_session is not None and token_session.expires_at > now:
                if self._revoke_family(session, token_session, now):
                    audit(session, "AUTH_LOGOUT", user_id, token_session.id)

    def current_user(self, token: str) -> User:
        user_id, session_id = access_identity(self.settings, token)
        with self.database.sessions() as session:
            query = select(User).where(User.id == user_id, User.is_active)
            if session_id is not None:
                query = query.join(
                    RefreshSession, RefreshSession.user_id == User.id
                ).where(
                    RefreshSession.id == session_id,
                    RefreshSession.revoked_at.is_(None),
                    RefreshSession.expires_at > utc_now(),
                )
            user = session.scalar(query)
            if user is None:
                raise invalid_auth()
            return user

    def _issue(
        self,
        session: Session,
        user_id: str,
        now: datetime,
        expires_at: datetime,
        previous: str | None,
    ) -> TokenPair:
        raw = token_urlsafe(32)
        row = RefreshSession(
            user_id=user_id,
            token_digest=sha256(raw.encode("ascii")).digest(),
            expires_at=expires_at,
            rotated_from=previous,
        )
        session.add(row)
        session.flush()
        audit(
            session,
            "AUTH_REFRESH_ROTATED" if previous else "AUTH_LOGIN",
            user_id,
            row.id,
        )
        issued = now.replace(microsecond=0, tzinfo=UTC)
        expiry = min(
            issued + timedelta(minutes=self.settings.access_token_minutes),
            expires_at.replace(tzinfo=UTC),
        )
        return TokenPair(
            access_token=sign_access(self.settings, user_id, issued, expiry, row.id),
            refresh_token=raw,
            expires_in=int((expiry - issued).total_seconds()),
        )

    @staticmethod
    def _lock_owner(session: Session, digest: bytes) -> User | None:
        user_id = session.scalar(
            select(RefreshSession.user_id).where(RefreshSession.token_digest == digest)
        )
        if user_id is None:
            return None
        return session.get(User, user_id, with_for_update=True)

    @staticmethod
    def _session_by_digest(
        session: Session, user_id: str, digest: bytes
    ) -> RefreshSession | None:
        return session.scalar(
            select(RefreshSession)
            .where(
                RefreshSession.user_id == user_id, RefreshSession.token_digest == digest
            )
            .with_for_update()
        )

    @staticmethod
    def _revoke_family(
        session: Session, submitted: RefreshSession, now: datetime
    ) -> bool:
        # All descendants share the original expiry. Locking reads see concurrent rotations
        # after waiting for the owner lock, regardless of the MySQL transaction snapshot.
        rows = session.scalars(
            select(RefreshSession)
            .where(
                RefreshSession.user_id == submitted.user_id,
                RefreshSession.expires_at == submitted.expires_at,
            )
            .with_for_update()
        ).all()
        children = {row.rotated_from: row for row in rows}
        revoked = False
        current = submitted
        seen = set()
        while current is not None and current.id not in seen:
            seen.add(current.id)
            if current.revoked_at is None:
                current.revoked_at = now
                revoked = True
            current = children.get(current.id)
        return revoked
