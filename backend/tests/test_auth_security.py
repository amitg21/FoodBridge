from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from app.core.auth_security import (
    JWT_AUDIENCE,
    JWT_ISSUER,
    AuthError,
    AuthLimits,
    Passwords,
    sign_access,
    verify_access,
)
from app.core.config import AuthSettings
from app.schemas.auth import Credentials, Registration


def test_password_hashing_and_generic_verification() -> None:
    passwords = Passwords(AuthLimits())
    password = SecretStr("synthetic password fixture")
    first = passwords.hash(password)
    second = passwords.hash(password)
    assert first.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert first != second
    assert passwords.verify(password, first)
    assert not passwords.verify(SecretStr("wrong synthetic input"), first)
    assert not passwords.verify(password, None)
    assert not passwords.verify(password, "malformed synthetic hash")


def test_shared_email_normalizer_and_display_name() -> None:
    registration = Registration(
        email="  Demo.User+Tag@EXAMPLE.INVALID ",
        display_name="  Example Donor ",
        password=SecretStr("Demo123 "),
        role="DONOR",
    )
    assert registration.email == "demo.user+tag@example.invalid"
    assert registration.display_name == "Example Donor"
    assert registration.password.get_secret_value() == "Demo123 "
    assert (
        Credentials(email=registration.email, password=registration.password).email
        == registration.email
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "missing-at"),
        ("email", "demo..user@example.invalid"),
        ("email", "é@example.invalid"),
        ("email", "demo@-invalid.test"),
        ("password", "seven77"),
        ("password", "a" * 129),
        ("password", "contains a control\ncharacter"),
        ("display_name", "    "),
        ("display_name", "z" * 121),
        ("role", "ADMIN"),
        ("role", "COLLECTOR"),
        ("is_active", True),
    ],
)
def test_registration_rejects_invalid_and_unexpected_fields(field, value) -> None:
    fields = {
        "email": "synthetic@example.invalid",
        "display_name": "Synthetic Donor",
        "password": "synthetic password fixture",
        "role": "DONOR",
    }
    with pytest.raises(ValidationError):
        Registration.model_validate(fields | {field: value})


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("JWT_SECRET", ""),
        ("JWT_SECRET", "A" * 43),
        ("JWT_ALGORITHM", "none"),
        ("ACCESS_TOKEN_MINUTES", "16"),
        ("REFRESH_TOKEN_DAYS", "8"),
    ],
)
def test_invalid_auth_configuration_is_rejected(
    configured_auth_secret, monkeypatch, name, value
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        AuthSettings()


def test_valid_token_has_only_required_claims(configured_auth_secret) -> None:
    settings = AuthSettings()
    user_id = str(uuid4())
    now = datetime.now(UTC).replace(microsecond=0)
    token = sign_access(settings, user_id, now, now + timedelta(minutes=15))
    assert verify_access(settings, token) == user_id
    claims = jwt.decode(token, options={"verify_signature": False})
    assert set(claims) == {"sub", "iat", "exp", "iss", "aud"}


@pytest.mark.parametrize(
    "case",
    [
        "malformed",
        "tampered",
        "expired",
        "algorithm",
        "issuer",
        "audience",
        "audience-list",
        "subject",
        "missing-exp",
        "future-iat",
    ],
)
def test_invalid_access_tokens_are_rejected(configured_auth_secret, case) -> None:
    settings = AuthSettings()
    now = int(datetime.now(UTC).timestamp())
    claims = {
        "sub": str(uuid4()),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "iat": now - 1,
        "exp": now + 60,
    }
    if case == "expired":
        claims["exp"] = now - 1
    if case == "issuer":
        claims["iss"] = "urn:other:issuer"
    if case == "audience":
        claims["aud"] = "urn:other:audience"
    if case == "audience-list":
        claims["aud"] = [JWT_AUDIENCE]
    if case == "subject":
        claims["sub"] = "not-a-uuid"
    if case == "missing-exp":
        del claims["exp"]
    if case == "future-iat":
        claims["iat"] = now + 45
    algorithm = "HS384" if case == "algorithm" else "HS256"
    key = (
        settings.signing_key().ljust(48, b"x")
        if case == "algorithm"
        else settings.signing_key()
    )
    token = jwt.encode(claims, key, algorithm=algorithm)
    if case == "malformed":
        token = "invalid"
    if case == "tampered":
        head, body, signature = token.split(".")
        token = ".".join(
            (head, body, ("B" if signature[0] == "A" else "A") + signature[1:])
        )
    with pytest.raises(AuthError) as error:
        verify_access(settings, token)
    assert error.value.status == 401


def test_rate_limits_bound_account_attempts_and_password_resources(monkeypatch) -> None:
    clock = 600
    monkeypatch.setattr("app.core.auth_security.monotonic", lambda: clock)
    limits = AuthLimits()
    for attempt in range(10):
        limits.allow("login", str(attempt), 30, email="demo@example.invalid")
    with pytest.raises(AuthError) as error:
        limits.allow("login", "different-ip", 30, email="demo@example.invalid")
    assert error.value.status == 429
    assert error.value.retry_after == 60
    clock += 60
    limits.allow("login", "different-ip", 30, email="demo@example.invalid")

    passwords = Passwords(limits)
    for _ in range(4):
        assert limits.password_slots.acquire(blocking=False)
    with pytest.raises(AuthError) as busy:
        passwords.hash(SecretStr("synthetic password fixture"))
    assert busy.value.status == 429
