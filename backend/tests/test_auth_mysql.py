from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update

from app.api.v1.auth import handle_auth_error, router
from app.core.auth_security import AuthError, refresh_digest, sign_access, utc_now
from app.core.config import AuthSettings
from app.models import AuditLog, OrganisationMember, RefreshSession, User
from app.schemas.auth import Registration
from app.services.auth import AuthService
from app.services.maintenance import prune_expired_credentials

pytestmark = pytest.mark.mysql
PASSWORD = "synthetic password fixture"


@pytest.fixture
def auth_app(auth_database, configured_auth_secret):
    test_app = FastAPI()
    test_app.add_exception_handler(AuthError, handle_auth_error)
    test_app.state.auth = AuthService(auth_database, AuthSettings())
    test_app.include_router(router, prefix="/api/v1")
    return test_app


@pytest.fixture
def client(auth_app):
    with TestClient(auth_app) as test_client:
        yield test_client


@pytest.fixture
def registered_emails(auth_database):
    emails = []
    yield emails

    with auth_database.sessions.begin() as session:
        ids = session.scalars(
            select(User.id).where(User.email_normalized.in_(emails))
        ).all()
        session.execute(
            update(RefreshSession)
            .where(RefreshSession.user_id.in_(ids))
            .values(rotated_from=None)
        )
        session.execute(delete(RefreshSession).where(RefreshSession.user_id.in_(ids)))
        session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(ids)))
        session.execute(delete(User).where(User.id.in_(ids)))


@pytest.fixture
def accounts(client, registered_emails):

    def register(role="DONOR", *, email=None, password=PASSWORD):
        normalized = email or f"synthetic.{uuid4().hex}+demo@example.invalid"
        registered_emails.append(normalized)
        response = client.post(
            "/api/v1/auth/register",
            json={
                "email": f" {normalized.upper()} ",
                "display_name": " Demo Person ",
                "password": password,
                "role": role,
            },
        )
        assert response.status_code == 201
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "id": response.json()["id"],
            "email": normalized,
            "display_name": "Demo Person",
            "role": role,
        }
        return response.json()

    return register


def login(client, user, password=PASSWORD):
    return client.post(
        "/api/v1/auth/login",
        json={"email": user["email"].upper(), "password": password},
    )


def headers(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}


def refresh(client, token):
    return client.post("/api/v1/auth/refresh", json={"refresh_token": token})


def logout(client, tokens, refresh_token=None):
    return client.post(
        "/api/v1/auth/logout",
        headers=headers(tokens),
        json={"refresh_token": refresh_token or tokens["refresh_token"]},
    )


def digest(token):
    return refresh_digest(SecretStr(token))


def test_concurrent_registration_returns_one_account(
    auth_app, auth_database, registered_emails
):
    email = f"synthetic.{uuid4().hex}@example.invalid"
    registered_emails.append(email)
    barrier = Barrier(2, timeout=5)
    auth = auth_app.state.auth

    def register(address):
        data = Registration.model_validate(
            {
                "email": address,
                "display_name": "Synthetic Donor",
                "password": PASSWORD,
                "role": "DONOR",
            }
        )
        barrier.wait()
        try:
            return auth.register(data, "test-client")
        except AuthError as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as threads:
        results = list(threads.map(register, [email, f" {email.upper()} "]))
    errors = [result for result in results if isinstance(result, AuthError)]
    assert len(errors) == 1 and errors[0].code == "EMAIL_CONFLICT"
    with auth_database.sessions() as session:
        user = session.scalars(select(User).where(User.email_normalized == email)).one()
        event = session.scalars(
            select(AuditLog).where(AuditLog.actor_user_id == user.id)
        ).one()
        assert event.action == "AUTH_REGISTERED"


def test_registration_validation_normalization_and_hash_storage(
    client, accounts, auth_database
):
    donor = accounts()
    recipient = accounts("RECIPIENT", password="Demo123 ")
    assert login(client, recipient, password="Demo123 ").status_code == 200
    for field, value in (
        ("password", "seven77"),
        ("email", "bad"),
        ("role", "COLLECTOR"),
        ("role", "ADMIN"),
        ("is_active", True),
    ):
        response = client.post(
            "/api/v1/auth/register",
            json={
                "email": "unregistered@example.invalid",
                "display_name": "Demo",
                "password": PASSWORD,
                "role": "DONOR",
            }
            | {field: value},
        )
        assert response.status_code == 422
        assert response.json()["error"]["details"] == []
        assert PASSWORD not in response.text
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f" {donor['email'].upper()} ",
            "display_name": "Duplicate",
            "password": PASSWORD,
            "role": "DONOR",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_CONFLICT"
    with auth_database.sessions() as session:
        for account in (donor, recipient):
            row = session.get(User, account["id"])
            assert row.password_hash.startswith("$argon2id$")
            assert PASSWORD not in row.password_hash
            assert (
                session.scalar(
                    select(OrganisationMember.id).where(
                        OrganisationMember.user_id == row.id
                    )
                )
                is None
            )


def test_login_me_disabled_deleted_and_missing_credentials(
    client, accounts, auth_app, auth_database
):
    user = accounts()
    successful = login(client, user)
    assert successful.status_code == 200
    tokens = successful.json()
    assert set(tokens) == {"access_token", "refresh_token", "token_type", "expires_in"}
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 900
    assert successful.headers["cache-control"] == "no-store"
    assert client.get("/api/v1/users/me", headers=headers(tokens)).json() == user
    now = utc_now()
    expired_token = sign_access(
        auth_app.state.auth.settings,
        user["id"],
        now - timedelta(minutes=16),
        now - timedelta(minutes=1),
    )
    missing = client.get("/api/v1/users/me")
    public_error = missing.json()["error"]
    for access_token in ("malformed", expired_token):
        rejected = client.get(
            "/api/v1/users/me", headers=headers({"access_token": access_token})
        )
        assert rejected.status_code == missing.status_code == 401
        assert rejected.json()["error"] == {
            **public_error,
            "request_id": rejected.json()["error"]["request_id"],
        }
        assert rejected.headers["www-authenticate"] == "Bearer"
        assert rejected.headers["cache-control"] == "no-store"

    with auth_database.sessions.begin() as session:
        session.get(User, user["id"]).role = "RECIPIENT"
    assert (
        client.get("/api/v1/users/me", headers=headers(tokens)).json()["role"]
        == "RECIPIENT"
    )
    with auth_database.sessions.begin() as session:
        session.get(User, user["id"]).is_active = False
    errors = (
        login(client, user, "wrong password"),
        login(client, user),
        login(client, {"email": "missing@example.invalid"}),
    )
    assert all(response.status_code == 401 for response in errors)
    assert {
        (response.json()["error"]["code"], response.json()["error"]["message"])
        for response in errors
    } == {("INVALID_CREDENTIALS", "Authentication failed.")}
    assert refresh(client, tokens["refresh_token"]).status_code == 401
    assert client.get("/api/v1/users/me", headers=headers(tokens)).status_code == 401

    # An unreferenced synthetic account can be removed to exercise a once-valid subject.
    with auth_database.sessions.begin() as session:
        deleted = User(
            email_normalized=f"{uuid4().hex}@example.invalid",
            display_name="Synthetic",
            role="DONOR",
            password_hash="fixture-only",
        )
        session.add(deleted)
        session.flush()
        session.expunge(deleted)
        session.execute(delete(User).where(User.id == deleted.id))
    now = utc_now()
    settings = auth_app.state.auth.settings
    token = sign_access(settings, deleted.id, now, now + timedelta(minutes=1))
    assert (
        client.get(
            "/api/v1/users/me", headers=headers({"access_token": token})
        ).status_code
        == 401
    )


def test_refresh_rotation_reuse_commits_and_preserves_other_families(
    client, accounts, auth_database
):
    user = accounts()
    initial = login(client, user).json()
    independent = login(client, user).json()
    rotated = refresh(client, initial["refresh_token"])
    assert rotated.status_code == 200
    successor = rotated.json()["refresh_token"]
    assert successor != initial["refresh_token"]
    with auth_database.sessions() as session:
        old, new = (
            session.scalar(
                select(RefreshSession).where(RefreshSession.token_digest == digest(raw))
            )
            for raw in (initial["refresh_token"], successor)
        )
        assert old.revoked_at is not None and new.revoked_at is None
        assert new.expires_at == old.expires_at
        assert new.rotated_from == old.id
        assert len(new.token_digest) == 32

    assert refresh(client, initial["refresh_token"]).status_code == 401
    assert refresh(client, successor).status_code == 401
    assert refresh(client, independent["refresh_token"]).status_code == 200
    assert refresh(client, token_urlsafe(32)).status_code == 401
    assert refresh(client, "malformed").status_code == 422
    assert client.get("/api/v1/users/me", headers=headers(initial)).status_code == 401
    assert (
        client.get("/api/v1/users/me", headers=headers(rotated.json())).status_code
        == 401
    )
    with auth_database.sessions() as session:
        reuse = session.scalar(
            select(AuditLog).where(
                AuditLog.action == "AUTH_REFRESH_REUSE",
                AuditLog.actor_user_id == user["id"],
            )
        )
        assert reuse.sanitized_metadata == {}


def test_refresh_rejects_expired_and_logged_out_sessions(
    client, accounts, auth_database
):
    user = accounts()
    expired = login(client, user).json()
    active = login(client, user).json()
    with auth_database.sessions.begin() as session:
        session.execute(
            update(RefreshSession)
            .where(RefreshSession.token_digest == digest(expired["refresh_token"]))
            .values(expires_at=utc_now() - timedelta(seconds=1))
        )
    assert refresh(client, expired["refresh_token"]).status_code == 401
    rotated = refresh(client, active["refresh_token"]).json()
    assert logout(client, rotated, active["refresh_token"]).status_code == 204
    repeated = logout(client, rotated, active["refresh_token"])
    assert repeated.status_code == 204 and repeated.content == b""
    assert refresh(client, rotated["refresh_token"]).status_code == 401
    assert client.get("/api/v1/users/me", headers=headers(rotated)).status_code == 401


def test_successive_refreshes_stop_at_original_family_deadline(
    client, accounts, auth_database, monkeypatch
):
    now = utc_now().replace(microsecond=0)
    deadline = now + timedelta(days=7)
    monkeypatch.setattr("app.services.auth.utc_now", lambda: now)
    user = accounts()
    initial = login(client, user)
    assert initial.status_code == 200

    now += timedelta(days=3)
    rotated = refresh(client, initial.json()["refresh_token"])
    assert rotated.status_code == 200
    assert rotated.json()["expires_in"] == 900

    now = deadline - timedelta(seconds=1)
    final = refresh(client, rotated.json()["refresh_token"])
    assert final.status_code == 200
    assert final.json()["expires_in"] == 1

    now = deadline
    assert refresh(client, final.json()["refresh_token"]).status_code == 401
    with auth_database.sessions() as session:
        family = session.scalars(
            select(RefreshSession).where(RefreshSession.user_id == user["id"])
        ).all()
        assert len(family) == 3
        assert {row.expires_at for row in family} == {deadline}


def test_logout_cannot_revoke_another_users_family(client, accounts):
    alice = login(client, accounts()).json()
    bob = login(client, accounts("RECIPIENT")).json()
    assert logout(client, alice, bob["refresh_token"]).status_code == 204
    assert refresh(client, bob["refresh_token"]).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/logout", json={"refresh_token": alice["refresh_token"]}
        ).status_code
        == 401
    )


def test_logout_revokes_refresh_session_after_access_expiry(client, accounts):
    user = accounts()
    tokens = login(client, user).json()
    now = datetime.now(UTC)
    expired = sign_access(
        AuthSettings(),
        user["id"],
        now - timedelta(minutes=20),
        now - timedelta(minutes=5),
    )
    assert logout(client, tokens | {"access_token": expired}).status_code == 204
    assert refresh(client, tokens["refresh_token"]).status_code == 401
    assert client.get("/api/v1/users/me", headers=headers(tokens)).status_code == 401


def test_maintenance_prunes_expired_refresh_chains_and_keeps_current_sessions(
    client, accounts, auth_database
):
    user = accounts()
    first = login(client, user).json()
    assert refresh(client, first["refresh_token"]).status_code == 200
    with auth_database.sessions.begin() as session:
        session.execute(
            update(RefreshSession)
            .where(RefreshSession.user_id == user["id"])
            .values(expires_at=utc_now() - timedelta(seconds=1))
        )
    current = login(client, user).json()
    prune_expired_credentials(auth_database)
    prune_expired_credentials(auth_database)
    with auth_database.sessions() as session:
        remaining = session.scalars(
            select(RefreshSession).where(RefreshSession.user_id == user["id"])
        ).one()
        assert remaining.token_digest == digest(current["refresh_token"])


def test_concurrent_refresh_has_one_successor_and_revokes_replayed_family(
    client, accounts, auth_database, auth_app
):
    user = accounts()
    raw = login(client, user).json()["refresh_token"]
    auth = auth_app.state.auth
    barrier = Barrier(2, timeout=5)

    def rotate(_attempt):
        barrier.wait()
        try:
            return auth.refresh(SecretStr(raw), "test-client")
        except AuthError as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as threads:
        results = list(threads.map(rotate, range(2)))
    errors = [result for result in results if isinstance(result, AuthError)]
    assert len(errors) == 1 and errors[0].status == 401
    with auth_database.sessions() as session:
        rows = session.scalars(
            select(RefreshSession).where(RefreshSession.user_id == user["id"])
        ).all()
        assert len(rows) == 2
        assert all(row.revoked_at is not None for row in rows)
        assert sum(row.rotated_from is not None for row in rows) == 1


def test_auth_body_limit(client):
    response = client.post(
        "/api/v1/auth/login",
        content=b" " * 8193,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
