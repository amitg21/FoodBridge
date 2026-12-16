from datetime import UTC, datetime
from hashlib import sha256
from secrets import token_urlsafe
from threading import BoundedSemaphore, Lock
from time import monotonic
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from argon2.low_level import Type
from pydantic import SecretStr

from app.core.config import AuthSettings


class AuthError(Exception):
    def __init__(
        self, status: int, code: str, message: str, *, retry_after: int | None = None
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.retry_after = retry_after


def invalid_auth() -> AuthError:
    return AuthError(401, "INVALID_CREDENTIALS", "Authentication failed.")


class AuthLimits:
    """Local, process-wide protection for the single-worker prototype."""

    def __init__(self) -> None:
        self._window = -1
        self._counts: dict[tuple[str, str], int] = {}
        self._lock = Lock()
        self.password_slots = BoundedSemaphore(4)

    def allow(
        self, action: str, ip: str, limit: int, *, email: str | None = None
    ) -> None:
        buckets = {("ip:" + action, ip): limit}
        if email is not None:
            buckets[("login-account", sha256(email.encode("ascii")).hexdigest())] = 10
        with self._lock:
            elapsed = int(monotonic())
            window, offset = divmod(elapsed, 60)
            if window != self._window:
                self._counts.clear()
                self._window = window
            if len(self._counts) + sum(
                key not in self._counts for key in buckets
            ) > 4096 or any(
                self._counts.get(key, 0) >= maximum for key, maximum in buckets.items()
            ):
                raise AuthError(
                    429, "RATE_LIMITED", "Try again later.", retry_after=60 - offset
                )
            for key in buckets:
                self._counts[key] = self._counts.get(key, 0) + 1


class Passwords:
    def __init__(self, limits: AuthLimits) -> None:
        self._slots = limits.password_slots
        self._hasher = PasswordHasher(
            time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID
        )
        self._dummy_hash = self._hasher.hash(token_urlsafe(32))

    def hash(self, password: SecretStr) -> str:
        self._acquire()
        try:
            return self._hasher.hash(password.get_secret_value())
        finally:
            self._slots.release()

    def verify(self, password: SecretStr, stored: str | None) -> bool:
        self._acquire()
        try:
            try:
                return (
                    self._hasher.verify(
                        stored if stored is not None else self._dummy_hash,
                        password.get_secret_value(),
                    )
                    and stored is not None
                )
            except VerifyMismatchError:
                return False
            except VerificationError, ValueError:
                # Keep malformed persisted hashes on the same expensive failure path.
                try:
                    self._hasher.verify(self._dummy_hash, password.get_secret_value())
                except VerifyMismatchError:
                    pass
                return False
        finally:
            self._slots.release()

    def _acquire(self) -> None:
        if not self._slots.acquire(blocking=False):
            raise AuthError(429, "RATE_LIMITED", "Try again later.", retry_after=1)


JWT_ISSUER = "urn:foodbridge:auth"
JWT_AUDIENCE = "urn:foodbridge:api"


def sign_access(
    settings: AuthSettings,
    user_id: str,
    now: datetime,
    expiry: datetime,
    session_id: str | None = None,
) -> str:
    return jwt.encode(
        {
            "sub": user_id,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "iat": now,
            "exp": expiry,
            **({"sid": session_id} if session_id is not None else {}),
        },
        settings.signing_key(),
        algorithm=settings.jwt_algorithm,
    )


def verify_access(settings: AuthSettings, token: str) -> str:
    return access_identity(settings, token)[0]


def access_identity(
    settings: AuthSettings, token: str, *, allow_expired: bool = False
) -> tuple[str, str | None]:
    if len(token) > 2048:
        raise invalid_auth()
    try:
        claims = jwt.decode(
            token,
            settings.signing_key(),
            algorithms=[settings.jwt_algorithm],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require": ["sub", "exp", "iat", "iss", "aud"],
                "strict_aud": True,
                "verify_exp": not allow_expired,
            },
        )
        user_id = str(UUID(claims["sub"]))
        if user_id != claims["sub"] or not all(
            type(claims[name]) is int for name in ("iat", "exp")
        ):
            raise ValueError
        session_id = claims.get("sid")
        if session_id is not None and str(UUID(session_id)) != session_id:
            raise ValueError
    except jwt.InvalidTokenError, TypeError, ValueError, OverflowError:
        raise invalid_auth() from None
    return user_id, session_id


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def refresh_digest(token: SecretStr) -> bytes:
    return sha256(token.get_secret_value().encode("ascii")).digest()
