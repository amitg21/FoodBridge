from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import handle_auth_error
from app.api.v1.organisations import legacy_locations_router, router
from app.cli.create_admin import provision_admin
from app.core.auth_security import AuthError, sign_access, utc_now
from app.core.config import AuthSettings
from app.models import (
    AuditLog,
    GeoFixtureSite,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
    OrganisationPrimaryLocation,
    User,
)
from app.schemas.auth import NewAccount
from app.schemas.geography import GeographicPageFilters
from app.schemas.organisations import OrganisationCreate, VerificationRequest
from app.services.auth import AuthService
from app.services.geography_discovery import RecipientDiscovery
from app.services.geography_places import assign_fixture
from app.services.organisations import OrganisationService

ORG_PATH = "/api/v1/organisations"
LOC_PATH = "/api/v1/locations"
OWN_ORG_PATH = "/api/v1/users/me/organisation"
pytestmark = pytest.mark.mysql


@pytest.fixture
def world(auth_database, configured_auth_secret):
    app = FastAPI()
    app.add_exception_handler(AuthError, handle_auth_error)
    settings = AuthSettings()
    app.state.auth = AuthService(auth_database, settings)
    app.include_router(router, prefix="/api/v1")
    app.include_router(legacy_locations_router, prefix="/api/v1")
    ids = []

    def actor(role, active=True):
        with auth_database.sessions.begin() as session:
            user = User(
                email_normalized=f"{uuid4().hex}@example.invalid",
                display_name="Synthetic Actor",
                role=role,
                password_hash="fixture-only",
                is_active=active,
            )
            session.add(user)
            session.flush()
            ids.append(user.id)
        return ids[-1]

    def headers(actor_id, key=None):
        now = datetime.now(UTC)
        result = {
            "Authorization": "Bearer "
            + sign_access(settings, actor_id, now, now + timedelta(minutes=1))
        }
        if key is not None:
            result["Idempotency-Key"] = key
        return result

    try:
        with TestClient(app) as client:
            yield client, actor, headers, ids, app.state.auth
    finally:
        with auth_database.sessions.begin() as session:
            org_ids = session.scalars(
                select(OrganisationMember.organisation_id).where(
                    OrganisationMember.user_id.in_(ids),
                    OrganisationMember.membership_role == "OWNER",
                )
            ).all()
            session.execute(
                delete(IdempotencyKey).where(IdempotencyKey.user_id.in_(ids))
            )
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(ids)))
            session.execute(
                delete(OrganisationPrimaryLocation).where(
                    OrganisationPrimaryLocation.organisation_id.in_(org_ids)
                )
            )
            session.execute(
                delete(Location).where(Location.organisation_id.in_(org_ids))
            )
            session.execute(
                delete(OrganisationMember).where(
                    OrganisationMember.organisation_id.in_(org_ids)
                )
            )
            session.execute(delete(Organisation).where(Organisation.id.in_(org_ids)))
            session.execute(delete(User).where(User.id.in_(ids)))


def onboard(client, headers, role="DONOR", **extra):
    return client.post(
        ORG_PATH,
        headers=headers,
        json={"name": "  Synthetic Board  ", "type": role} | extra,
    )


def seed_submitted_location(database, org_id):
    org_id = str(org_id)
    with database.sessions.begin() as session:
        organisation = session.get(Organisation, org_id)
        site = session.get(GeoFixtureSite, "lake-west-a")
        location = Location(organisation_id=org_id, label="Synthetic review fixture")
        assign_fixture(location, site)
        session.add(location)
        session.flush()
        session.add(
            OrganisationPrimaryLocation(
                organisation_id=org_id,
                location_id=location.id,
                submitted_at=utc_now(),
                review_state="SUBMITTED",
                review_version=organisation.verification_version,
            )
        )


def test_primary_submission_gates_approval_and_replays_exactly(world, auth_database):
    client, actor, headers, _, _ = world
    owner, admin = actor("RECIPIENT"), actor("ADMIN")
    org_id = onboard(client, headers(owner), "RECIPIENT").json()["id"]
    queue_path = f"{ORG_PATH}/verification-queue"
    assert client.get(queue_path).status_code == 401
    assert client.get(queue_path, headers=headers(owner)).status_code == 403
    assert client.get(queue_path, headers=headers(admin)).json()["items"] == []
    path = f"{ORG_PATH}/{org_id}/verification-submissions"
    fixture = {"city_id": "lake-city", "area_id": "lake-west", "site_id": "lake-west-a"}
    body = {
        "fixture": fixture,
        "label": "Synthetic primary",
        "expected_verification_version": 0,
        "publish_coarse_area": True,
    }
    assert decide(client, org_id, headers(admin, "unsubmitted")).status_code == 409
    assert (
        client.post(
            path,
            headers=headers(owner, "key"),
            json=body | {"fixture": fixture | {"city_id": "river-city"}},
        ).status_code
        == 422
    )
    submitted = client.post(path, headers=headers(owner, "key"), json=body)
    assert submitted.status_code == 200
    assert submitted.json() == {
        "id": org_id,
        "review_state": "SUBMITTED",
        "verification_status": "PENDING",
        "verification_version": 1,
    }
    repeat = client.post(path, headers=headers(owner, "key"), json=body)
    assert repeat.json() == submitted.json()
    assert repeat.headers["Idempotency-Replayed"] == "true"
    queue = client.get(queue_path, headers=headers(admin))
    assert queue.headers["Cache-Control"] == "no-store"
    (item,) = queue.json()["items"]
    assert item == {
        "id": org_id,
        "name": "Synthetic Board",
        "type": "RECIPIENT",
        "verification_status": "PENDING",
        "verification_version": 1,
        "submitted_at": item["submitted_at"],
        "primary": {
            "city_id": "lake-city",
            "area_id": "lake-west",
            "area_label": "West Landing",
        },
    }
    assert decide(client, org_id, headers(admin, "stale"), version=0).status_code == 409
    assert (
        decide(client, org_id, headers(admin, "approved"), version=1).status_code == 200
    )
    assert client.get(queue_path, headers=headers(admin)).json()["items"] == []
    refreshed = client.get(OWN_ORG_PATH, headers=headers(owner)).json()[
        "location_review"
    ]
    assert refreshed == {
        "review_state": "APPROVED",
        "verification_version": 2,
        "primary": {
            "city_id": "lake-city",
            "area_id": "lake-west",
            "area_label": "West Landing",
        },
    }
    with auth_database.sessions() as session:
        primary = session.get(OrganisationPrimaryLocation, org_id)
        location_id = primary.location_id
        assert session.get(Location, location_id).publish_coarse_area
    edits = client.patch(
        f"{LOC_PATH}/{location_id}", headers=headers(owner), json={"latitude": 0}
    )
    assert edits.status_code == 422
    moved_body = body | {
        "fixture": fixture | {"area_id": "lake-east", "site_id": "lake-east-a"},
        "expected_verification_version": 2,
    }
    moved = client.post(path, headers=headers(owner, "move"), json=moved_body)
    assert moved.status_code == 200
    assert moved.json() == {
        "id": org_id,
        "review_state": "APPROVED",
        "verification_status": "VERIFIED",
        "verification_version": 3,
    }
    replayed = client.post(path, headers=headers(owner, "move"), json=moved_body)
    assert replayed.headers["Idempotency-Replayed"] == "true"
    assert replayed.json() == moved.json()
    assert client.get(queue_path, headers=headers(admin)).json()["items"] == []
    assert (
        decide(
            client,
            org_id,
            headers(admin, "stale-suspend"),
            "SUSPEND",
            "VERIFIED",
            version=2,
        ).status_code
        == 409
    )
    assert (
        decide(
            client, org_id, headers(admin, "suspend"), "SUSPEND", "VERIFIED", version=3
        ).status_code
        == 200
    )
    corrected = client.post(
        path,
        headers=headers(owner, "correction"),
        json=body
        | {
            "fixture": fixture | {"site_id": "lake-west-b"},
            "expected_verification_version": 4,
        },
    )
    assert corrected.status_code == 200
    assert corrected.json()["verification_status"] == "SUSPENDED"
    assert corrected.json()["verification_version"] == 5
    (suspended,) = client.get(queue_path, headers=headers(admin)).json()["items"]
    assert (
        suspended["id"],
        suspended["verification_status"],
        suspended["verification_version"],
    ) == (org_id, "SUSPENDED", 5)
    assert (
        decide(
            client, org_id, headers(admin, "corrected"), expected="SUSPENDED", version=5
        ).status_code
        == 200
    )
    assert client.get(queue_path, headers=headers(admin)).json()["items"] == []


def test_donor_discovery_uses_opt_in_deduplicates_and_uses_shared_detail_scope(
    world, auth_database
):
    client, actor, headers, _, _ = world
    donor, recipient, unmapped, admin = (
        actor("DONOR"),
        actor("RECIPIENT"),
        actor("RECIPIENT"),
        actor("ADMIN"),
    )
    donor_org = onboard(client, headers(donor)).json()["id"]
    recipient_org = onboard(client, headers(recipient), "RECIPIENT").json()["id"]
    unmapped_org = onboard(client, headers(unmapped), "RECIPIENT").json()["id"]
    seed_submitted_location(auth_database, recipient_org)
    assert (
        decide(client, recipient_org, headers(admin, "approve-recipient")).status_code
        == 200
    )
    with auth_database.sessions.begin() as session:
        for target in (donor_org, unmapped_org):
            session.get(Organisation, target).verification_status = "VERIFIED"
        primary = session.get(OrganisationPrimaryLocation, recipient_org)
        session.get(Location, primary.location_id).publish_coarse_area = True
        for target in (recipient_org, unmapped_org):
            site = session.get(GeoFixtureSite, "lake-east-a")
            place = Location(
                organisation_id=target,
                label="Fictional published area",
                publish_coarse_area=True,
            )
            assign_fixture(place, site)
            session.add(place)
            if target == recipient_org:
                session.flush()
                published_location_id = place.id
    service = RecipientDiscovery(auth_database, demo_mode=True)
    filters = GeographicPageFilters(
        city_id="lake-city",
        origin="area",
        origin_area_id="lake-west",
        mode="same_city",
        limit=1,
    )
    view = service.read(donor, filters)
    assert view.total == 1
    assert str(view.items[0].id) == recipient_org
    assert view.items[0].geography.area_id == "lake-west"
    assert view.items == service.read(donor, filters, UUID(recipient_org)).items
    assert service.read(donor, filters.model_copy(update={"offset": 1})).items == []
    river = GeographicPageFilters(city_id="river-city")
    assert service.read(donor, river).items == []

    moved = client.patch(
        f"{LOC_PATH}/{published_location_id}",
        headers=headers(recipient),
        json={
            "fixture": {
                "city_id": "river-city",
                "area_id": "river-north",
                "site_id": "river-north-a",
            }
        },
    )
    assert moved.status_code == 200
    assert service.read(donor, river).items == []
    consented = client.patch(
        f"{LOC_PATH}/{published_location_id}",
        headers=headers(recipient),
        json={"publish_coarse_area": True},
    )
    assert consented.status_code == 200
    assert str(service.read(donor, river).items[0].id) == recipient_org


def decide(
    client,
    org_id,
    headers,
    action="APPROVE",
    expected="PENDING",
    reason="REVIEW_COMPLETED",
    *,
    version=0,
):
    return client.post(
        f"{ORG_PATH}/{org_id}/verify",
        headers=headers,
        json={
            "action": action,
            "expected_status": expected,
            "expected_version": version,
            "reason": reason,
        },
    )


@pytest.mark.parametrize("role", ["DONOR", "RECIPIENT"])
def test_onboarding_and_atomic_owner_membership(world, auth_database, role):
    client, actor, headers, _, _ = world
    owner = actor(role)
    assert client.get(OWN_ORG_PATH, headers=headers(owner)).json() is None
    response = onboard(client, headers(owner), role)
    assert response.status_code == 201
    result = response.json()
    assert result == {
        "id": result["id"],
        "name": "Synthetic Board",
        "type": role,
        "verification_status": "PENDING",
        "verification_version": 0,
        "verified_at": None,
    }
    with auth_database.sessions() as session:
        membership = session.scalars(
            select(OrganisationMember).where(OrganisationMember.user_id == owner)
        ).one()
        assert (membership.membership_role, membership.organisation_id) == (
            "OWNER",
            result["id"],
        )
    assert onboard(client, headers(owner), role).status_code == 409
    assert client.get(OWN_ORG_PATH, headers=headers(owner)).json() == {
        "organisation": result,
        "membership_role": "OWNER",
        "location_review": {
            "review_state": "NOT_SUBMITTED",
            "verification_version": 0,
            "primary": None,
        },
    }


def test_own_organisation_lookup_requires_auth_and_matching_membership(
    world, auth_database
):
    client, actor, headers, _, _ = world
    owner, member, outsider = (actor("DONOR") for _ in range(3))
    admin = actor("ADMIN")
    mismatched = actor("RECIPIENT")
    disabled = actor("DONOR", active=False)
    organisation = onboard(client, headers(owner)).json()
    with auth_database.sessions.begin() as session:
        session.add_all(
            OrganisationMember(
                user_id=user,
                organisation_id=organisation["id"],
                membership_role="MEMBER",
            )
            for user in (member, mismatched, disabled)
        )
    assert client.get(OWN_ORG_PATH).status_code == 401
    assert client.get(OWN_ORG_PATH, headers=headers(disabled)).status_code == 401
    for user in (outsider, admin, mismatched):
        response = client.get(OWN_ORG_PATH, headers=headers(user))
        assert response.status_code == 200
        assert response.json() is None
    response = client.get(OWN_ORG_PATH, headers=headers(member))
    assert response.status_code == 200
    assert response.json() == {
        "organisation": organisation,
        "membership_role": "MEMBER",
        "location_review": {
            "review_state": "NOT_SUBMITTED",
            "verification_version": 0,
            "primary": None,
        },
    }


def test_onboarding_permission_rejections(world):
    client, actor, headers, _, _ = world
    donor = actor("DONOR")
    for field, value in (
        ("verification_status", "VERIFIED"),
        ("verified_by", str(uuid4())),
        ("verified_at", "2035-01-01"),
        ("verification_version", 1),
        ("membership_role", "OWNER"),
        ("role", "ADMIN"),
    ):
        assert onboard(client, headers(donor), **{field: value}).status_code == 422
    assert onboard(client, headers(donor), "RECIPIENT").status_code == 403
    assert onboard(client, headers(actor("ADMIN"))).status_code == 403
    assert onboard(client, headers(actor("COLLECTOR"))).status_code == 403
    assert onboard(client, headers(actor("DONOR", active=False))).status_code == 401
    assert onboard(client, {}).status_code == 401


def test_scope_hides_other_organisations_and_limits_writes(world, auth_database):
    client, actor, headers, _, _ = world
    owner, member, outsider = (actor("DONOR") for _ in range(3))
    admin = actor("ADMIN")
    org_id = onboard(client, headers(owner)).json()["id"]
    url = f"{ORG_PATH}/{org_id}"
    with auth_database.sessions.begin() as session:
        session.add(
            OrganisationMember(
                user_id=member, organisation_id=org_id, membership_role="MEMBER"
            )
        )
    for user_id in (owner, member, admin):
        assert client.get(url, headers=headers(user_id)).status_code == 200
    for user_id in (outsider, member, admin):
        response = client.patch(
            url, headers=headers(user_id), json={"name": "Synthetic Rename"}
        )
        assert response.status_code == (403 if user_id == member else 404)
    missing = client.get(f"{ORG_PATH}/{uuid4()}", headers=headers(outsider))
    inaccessible = client.get(url, headers=headers(outsider))
    assert missing.status_code == inaccessible.status_code == 404
    assert missing.json()["error"]["message"] == inaccessible.json()["error"]["message"]
    assert (
        client.patch(
            url, headers=headers(owner), json={"name": "Synthetic Rename"}
        ).json()["name"]
        == "Synthetic Rename"
    )
    assert (
        client.patch(
            url, headers=headers(owner), json={"name": "Synthetic", "type": "RECIPIENT"}
        ).status_code
        == 422
    )


def test_active_verification_api_cannot_approve_or_decline_donors(world, auth_database):
    client, actor, headers, _, _ = world
    donor, recipient, admin = actor("DONOR"), actor("RECIPIENT"), actor("ADMIN")
    org_id = onboard(client, headers(donor)).json()["id"]
    recipient_org_id = onboard(client, headers(recipient), "RECIPIENT").json()["id"]
    seed_submitted_location(auth_database, org_id)
    seed_submitted_location(auth_database, recipient_org_id)

    for action in ("APPROVE", "REJECT"):
        rejected = decide(
            client, org_id, headers(admin, action), action, "PENDING", version=0
        )
        assert rejected.status_code == 403
    profile = client.get(OWN_ORG_PATH, headers=headers(donor)).json()["organisation"]
    assert profile["verification_status"] == "PENDING"
    assert profile["verification_version"] == 0
    assert profile["verified_at"] is None
    queue = client.get(f"{ORG_PATH}/verification-queue", headers=headers(admin)).json()
    assert [(item["id"], item["type"]) for item in queue["items"]] == [
        (recipient_org_id, "RECIPIENT")
    ]

    suspended = decide(
        client, org_id, headers(admin, "pause"), "SUSPEND", "PENDING", version=0
    )
    assert suspended.status_code == 200
    assert suspended.json()["verification_status"] == "SUSPENDED"
    restored = decide(
        client, org_id, headers(admin, "restore"), "APPROVE", "SUSPENDED", version=1
    )
    assert restored.status_code == 200
    assert restored.json()["verification_status"] == "PENDING"
    assert (
        client.get(OWN_ORG_PATH, headers=headers(donor)).json()["organisation"][
            "verified_at"
        ]
        is None
    )


def test_verification_roles_and_state_transitions(world, auth_database):
    client, actor, headers, _, _ = world
    donor, recipient, admin = actor("DONOR"), actor("RECIPIENT"), actor("ADMIN")
    org_id = onboard(client, headers(recipient), "RECIPIENT").json()["id"]
    for unauthorized in (donor, recipient):
        assert (
            decide(client, org_id, headers(unauthorized, "unauthorized")).status_code
            == 403
        )
    assert (
        decide(
            client, org_id, headers(actor("ADMIN", active=False), "disabled")
        ).status_code
        == 401
    )
    assert decide(client, org_id, headers(admin)).status_code == 422
    assert (
        decide(client, org_id, headers(admin, "invalid"), "SUSPEND").status_code == 409
    )
    request_headers = headers(admin, "missing-version")
    missing_version = client.post(
        f"{ORG_PATH}/{org_id}/verify",
        headers=request_headers,
        json={
            "action": "APPROVE",
            "expected_status": "PENDING",
            "reason": "REVIEW_COMPLETED",
        },
    )
    assert missing_version.status_code == 422
    assert missing_version.json()["error"]["code"] == "INVALID_INPUT"
    assert (
        decide(client, org_id, headers(admin, "no-submission")).json()["error"]["code"]
        == "VERIFICATION_SUBMISSION_REQUIRED"
    )
    seed_submitted_location(auth_database, org_id)
    for index, (action, expected, state) in enumerate(
        [
            ("REJECT", "PENDING", "REJECTED"),
            ("APPROVE", "REJECTED", "VERIFIED"),
            ("SUSPEND", "VERIFIED", "SUSPENDED"),
            ("APPROVE", "SUSPENDED", "VERIFIED"),
        ]
    ):
        result = decide(
            client,
            org_id,
            headers(admin, f"decision-{index}"),
            action,
            expected,
            version=index,
        )
        assert result.status_code == 200
        assert result.json()["verification_status"] == state
        assert result.json()["verification_version"] == index + 1
        assert result.json()["verified_by"] == admin
    stale = decide(
        client, org_id, headers(admin, "stale"), "SUSPEND", "VERIFIED", version=2
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERIFICATION_STATE_CONFLICT"
    wrong_status = decide(
        client, org_id, headers(admin, "wrong-status"), "SUSPEND", "PENDING", version=4
    )
    assert wrong_status.status_code == 409

    renamed = client.patch(
        f"{ORG_PATH}/{org_id}",
        headers=headers(recipient),
        json={"name": "Synthetic Renamed"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["verification_version"] == 4
    with auth_database.sessions() as session:
        org = session.get(Organisation, org_id)
        audit = session.scalars(
            select(AuditLog).where(AuditLog.entity_id == org_id)
        ).all()
        assert org.verification_version == 4
        versions = {
            item.sanitized_metadata["verification_version"]: item for item in audit
        }
        assert len(audit) == 4
        assert set(versions) == {1, 2, 3, 4}
        latest = versions[4]
        assert latest.created_at == org.verified_at
        assert (
            len(
                session.scalars(
                    select(IdempotencyKey).where(IdempotencyKey.user_id == admin)
                ).all()
            )
            == 4
        )
        assert latest.actor_user_id == admin
        assert latest.sanitized_metadata == {
            "from_status": "SUSPENDED",
            "to_status": "VERIFIED",
            "verification_version": 4,
            "reason": "REVIEW_COMPLETED",
        }


def test_idempotency_replays_original_result_and_isolates_scope(world, auth_database):
    client, actor, headers, _, _ = world
    first, second = actor("ADMIN"), actor("ADMIN")
    org_id = onboard(client, headers(actor("RECIPIENT")), "RECIPIENT").json()["id"]
    seed_submitted_location(auth_database, org_id)
    key = "synthetic-retry"
    with auth_database.sessions.begin() as session:
        session.add(
            IdempotencyKey(
                user_id=first,
                operation="test.other.operation",
                key=sha256(key.encode()).digest(),
                request_digest=bytes(32),
                safe_result_reference=str(uuid4()),
                expires_at=utc_now() + timedelta(hours=24),
            )
        )
    initial = decide(client, org_id, headers(first, key))
    assert initial.status_code == 200
    assert initial.json()["verification_version"] == 1
    different_version = decide(client, org_id, headers(first, key), version=1)
    assert different_version.status_code == 409
    assert different_version.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert (
        decide(client, org_id, headers(first, key), reason="POLICY_CONCERN").json()[
            "error"
        ]["code"]
        == "IDEMPOTENCY_CONFLICT"
    )
    assert (
        decide(
            client, org_id, headers(second, key), "SUSPEND", "VERIFIED", version=1
        ).status_code
        == 200
    )
    assert decide(client, org_id, headers(first, key)).json() == initial.json()
    current = client.get(f"{ORG_PATH}/{org_id}", headers=headers(first)).json()
    assert (current["verification_status"], current["verification_version"]) == (
        "SUSPENDED",
        2,
    )
    with auth_database.sessions.begin() as session:
        saved = session.scalars(
            select(IdempotencyKey).where(
                IdempotencyKey.user_id == first,
                IdempotencyKey.operation == "organisation.verify",
            )
        ).one()
        assert saved.key == sha256(key.encode()).digest()
        assert session.get(AuditLog, saved.safe_result_reference) is not None
        assert (
            len(
                session.scalars(
                    select(AuditLog).where(AuditLog.entity_id == org_id)
                ).all()
            )
            == 2
        )
        saved.expires_at = utc_now() - timedelta(seconds=1)
    renewed = decide(
        client, org_id, headers(first, key), "APPROVE", "SUSPENDED", version=2
    )
    assert renewed.status_code == 200
    assert renewed.json()["verification_version"] == 3


def test_pre_version_replay_preserves_original_decision_until_expiry(
    world, auth_database
):
    client, actor, headers, _, _ = world
    admin = actor("ADMIN")
    org_id = onboard(client, headers(actor("DONOR"))).json()["id"]
    old_key = "synthetic-before-0004"
    decided_at = utc_now()
    body = {
        "action": "APPROVE",
        "expected_status": "PENDING",
        "reason": "REVIEW_COMPLETED",
    }
    with auth_database.sessions.begin() as session:
        row = session.get(Organisation, org_id)
        row.verification_status = "VERIFIED"
        row.verified_by, row.verified_at = admin, decided_at
        legacy_event = AuditLog(
            actor_user_id=admin,
            action="ORGANISATION_VERIFICATION",
            entity_type="organisation",
            entity_id=org_id,
            created_at=decided_at,
            sanitized_metadata={
                "from_status": "PENDING",
                "to_status": "VERIFIED",
                "reason": body["reason"],
            },
        )
        session.add(legacy_event)
        session.flush()
        event_id = legacy_event.id
        fingerprint = f"{org_id}:APPROVE:PENDING:REVIEW_COMPLETED".encode("ascii")
        saved = IdempotencyKey(
            user_id=admin,
            operation="organisation.verify",
            key=sha256(old_key.encode()).digest(),
            request_digest=sha256(fingerprint).digest(),
            safe_result_reference=event_id,
            expires_at=decided_at + timedelta(hours=24),
        )
        session.add(saved)
        session.flush()
        record_id = saved.id

    changed = decide(
        client, org_id, headers(admin, "suspension"), "SUSPEND", "VERIFIED"
    )
    assert changed.status_code == 200
    assert changed.json()["verification_version"] == 1
    url = f"{ORG_PATH}/{org_id}/verify"
    replay = client.post(url, headers=headers(admin, old_key), json=body)
    assert replay.status_code == 200
    assert replay.json() == {
        "id": org_id,
        "verification_status": "VERIFIED",
        "verification_version": 0,
        "verified_by": admin,
        "verified_at": decided_at.replace(tzinfo=UTC)
        .isoformat()
        .replace("+00:00", "Z"),
    }
    assert decide(client, org_id, headers(admin, old_key)).status_code == 409
    with auth_database.sessions.begin() as session:
        row = session.get(Organisation, org_id)
        assert (row.verification_status, row.verification_version) == ("SUSPENDED", 1)
        assert (
            len(
                session.scalars(
                    select(AuditLog).where(AuditLog.entity_id == org_id)
                ).all()
            )
            == 2
        )
        saved = session.get(IdempotencyKey, record_id)
        assert saved.safe_result_reference == event_id
        saved.expires_at = utc_now() - timedelta(seconds=1)
    assert (
        client.post(url, headers=headers(admin, old_key), json=body).status_code == 422
    )
    with auth_database.sessions() as session:
        assert session.get(IdempotencyKey, record_id).safe_result_reference == event_id
        assert session.get(Organisation, org_id).verification_version == 1


def test_verification_rechecks_current_admin_authority_before_idempotent_replay(
    world, auth_database
):
    client, actor, headers, _, _ = world
    admin = actor("ADMIN")
    org_id = onboard(client, headers(actor("RECIPIENT")), "RECIPIENT").json()["id"]
    seed_submitted_location(auth_database, org_id)
    approval = headers(admin, "original-approval")
    suspension = {**approval, "Idempotency-Key": "new-suspension"}
    assert decide(client, org_id, approval).status_code == 200

    with auth_database.sessions.begin() as session:
        session.get(User, admin).role = "RECIPIENT"
    for request in (
        decide(client, org_id, approval),
        decide(client, org_id, suspension, "SUSPEND", "VERIFIED", version=1),
    ):
        assert request.status_code == 403
        assert request.json()["error"]["code"] == "FORBIDDEN"

    with auth_database.sessions.begin() as session:
        user = session.get(User, admin)
        user.role = "ADMIN"
        user.is_active = False
    assert decide(client, org_id, approval).status_code == 401

    with auth_database.sessions() as session:
        organisation = session.get(Organisation, org_id)
        assert organisation.verification_status == "VERIFIED"
        assert organisation.verification_version == 1
        event = session.scalars(
            select(AuditLog).where(AuditLog.entity_id == org_id)
        ).one()
        key = session.scalars(
            select(IdempotencyKey).where(IdempotencyKey.user_id == admin)
        ).one()
        assert event.actor_user_id == admin
        assert key.key == sha256(b"original-approval").digest()


def parallel_call(values, call):
    barrier = Barrier(2, timeout=5)

    def attempt(value):
        barrier.wait()
        try:
            return call(value)
        except AuthError as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as threads:
        return list(threads.map(attempt, values))


def test_concurrent_onboarding_creates_one_organisation(world, auth_database):
    _, actor, _, _, _ = world
    owner = actor("DONOR")
    service = OrganisationService(auth_database)
    results = parallel_call(
        ("Synthetic A", "Synthetic B"),
        lambda name: service.create(owner, OrganisationCreate(type="DONOR", name=name)),
    )
    errors = [item for item in results if isinstance(item, AuthError)]
    assert [item.status for item in errors] == [409]
    with auth_database.sessions() as session:
        assert session.scalars(
            select(OrganisationMember).where(OrganisationMember.user_id == owner)
        ).one()


@pytest.mark.parametrize("duplicate", [True, False])
def test_concurrent_verification_commits_one_decision(world, auth_database, duplicate):
    client, actor, headers, _, _ = world
    admin = actor("ADMIN")
    other = admin if duplicate else actor("ADMIN")
    org_id = UUID(
        onboard(client, headers(actor("RECIPIENT")), "RECIPIENT").json()["id"]
    )
    seed_submitted_location(auth_database, org_id)
    service = OrganisationService(auth_database)
    results = parallel_call(
        ((admin, "APPROVE"), (other, "APPROVE" if duplicate else "REJECT")),
        lambda item: service.verify(
            item[0],
            org_id,
            "simultaneous-key",
            VerificationRequest(
                action=item[1],
                expected_status="PENDING",
                expected_version=0,
                reason="REVIEW_COMPLETED",
            ),
        ),
    )
    if duplicate:
        assert results[0] == results[1]
        assert results[0].verification_status == "VERIFIED"
    else:
        errors = [item for item in results if isinstance(item, AuthError)]
        assert [item.code for item in errors] == ["VERIFICATION_STATE_CONFLICT"]
    with auth_database.sessions() as session:
        assert session.get(Organisation, str(org_id)).verification_version == 1
        audit = session.scalars(
            select(AuditLog).where(AuditLog.entity_id == str(org_id))
        ).one()
        assert audit.sanitized_metadata["verification_version"] == 1


def test_onboarding_rolls_back_after_membership_write_fails(world, auth_database):
    client, actor, headers, _, _ = world
    owner = actor("DONOR")
    name = f"Synthetic rollback {uuid4()}"

    def reject(session, _context):
        if any(isinstance(row, OrganisationMember) for row in session.new):
            raise SQLAlchemyError("Synthetic failure after flush")

    event.listen(auth_database.sessions, "after_flush", reject)
    try:
        assert onboard(client, headers(owner), name=name).status_code == 503
    finally:
        event.remove(auth_database.sessions, "after_flush", reject)
    with auth_database.sessions() as session:
        assert (
            session.scalar(select(Organisation.id).where(Organisation.name == name))
            is None
        )
        assert (
            session.scalar(
                select(OrganisationMember.id).where(OrganisationMember.user_id == owner)
            )
            is None
        )


def test_verification_rolls_back_state_audit_and_key_together(world, auth_database):
    client, actor, headers, _, _ = world
    admin = actor("ADMIN")
    org_id = onboard(client, headers(actor("RECIPIENT")), "RECIPIENT").json()["id"]
    seed_submitted_location(auth_database, org_id)
    auth = headers(admin, "rollback-key")

    def reject(session, _context):
        if any(isinstance(row, IdempotencyKey) for row in session.new):
            raise SQLAlchemyError("Synthetic failure after flush")

    event.listen(auth_database.sessions, "after_flush", reject)
    try:
        assert decide(client, org_id, auth).status_code == 503
    finally:
        event.remove(auth_database.sessions, "after_flush", reject)
    with auth_database.sessions() as session:
        organisation = session.get(Organisation, org_id)
        assert organisation.verification_status == "PENDING"
        assert organisation.verification_version == 0
        assert (
            session.scalar(select(AuditLog.id).where(AuditLog.entity_id == org_id))
            is None
        )
        assert (
            session.scalar(
                select(IdempotencyKey.id).where(IdempotencyKey.user_id == admin)
            )
            is None
        )
    retried = decide(client, org_id, auth)
    assert retried.status_code == 200
    assert retried.json()["verification_version"] == 1


def test_location_creation_validation_and_privacy(world, auth_database):
    client, actor, headers, _, _ = world
    owner, member, outsider = (actor("DONOR") for _ in range(3))
    admin = actor("ADMIN")
    org_id = onboard(client, headers(owner)).json()["id"]
    payload = {
        "organisation_id": org_id,
        "label": "Synthetic pickup",
        "address_private": "Synthetic address",
        "latitude": 45.125000,
        "longitude": 12.75,
    }
    assert (
        client.post(
            LOC_PATH, headers=headers(owner), json=payload | {"latitude": 90.01}
        ).status_code
        == 422
    )
    assert (
        client.post(
            LOC_PATH, headers=headers(owner), json=payload | {"longitude": -180.01}
        ).status_code
        == 422
    )
    assert (
        client.post(
            LOC_PATH, headers=headers(owner), json=payload | {"address_private": " "}
        ).status_code
        == 422
    )
    assert (
        client.post(LOC_PATH, headers=headers(outsider), json=payload).status_code
        == 404
    )
    with auth_database.sessions.begin() as session:
        session.add(
            OrganisationMember(
                user_id=member, organisation_id=org_id, membership_role="MEMBER"
            )
        )
    assert (
        client.post(LOC_PATH, headers=headers(member), json=payload).status_code == 403
    )
    response = client.post(LOC_PATH, headers=headers(owner), json=payload)
    assert response.status_code == 201
    location = response.json()
    url = f"{LOC_PATH}/{location['id']}"
    assert client.get(url, headers=headers(member)).json() == location
    assert (
        client.patch(url, headers=headers(member), json={"label": "New"}).status_code
        == 403
    )
    for unrelated in (outsider, admin):
        error = client.get(url, headers=headers(unrelated))
        assert error.status_code == 404
        assert payload["address_private"] not in error.text
        assert (
            client.patch(
                url, headers=headers(unrelated), json={"label": "New"}
            ).status_code
            == 404
        )
    assert (
        client.patch(url, headers=headers(owner), json={"latitude": 48.25}).json()[
            "latitude"
        ]
        == 48.25
    )
    assert (
        client.patch(
            url, headers=headers(owner), json={"organisation_id": str(uuid4())}
        ).status_code
        == 422
    )
    assert (
        decide(
            client, org_id, headers(admin, "suspend"), "SUSPEND", "PENDING"
        ).status_code
        == 200
    )
    assert (
        client.patch(url, headers=headers(owner), json={"label": "New"}).status_code
        == 409
    )
    profile = client.get(f"{ORG_PATH}/{org_id}", headers=headers(admin)).json()
    assert profile["verification_version"] == 1
    assert not {"address_private", "latitude", "longitude"} & profile.keys()


def test_synthetic_admin_provisioning_hashes_and_never_elevates(world, auth_database):
    _, actor, _, ids, auth = world
    data = NewAccount.model_validate(
        {
            "email": f"synthetic.{uuid4().hex}@example.invalid",
            "display_name": "Synthetic Admin",
            "password": "synthetic fixture password",
        }
    )
    administrator = provision_admin(auth_database, data)
    ids.append(str(administrator.id))
    assert administrator.role == "ADMIN"
    with pytest.raises(AuthError, match="Registration could not be completed"):
        provision_admin(auth_database, data)
    donor = actor("DONOR")
    with auth_database.sessions() as session:
        row = session.get(User, str(administrator.id))
        assert row.password_hash.startswith("$argon2id$")
        assert auth.passwords.verify(data.password, row.password_hash)
        audit = session.scalars(
            select(AuditLog).where(AuditLog.actor_user_id == row.id)
        ).one()
        assert audit.action == "LOCAL_ADMIN_CREATED" and audit.sanitized_metadata == {}
        donor_email = session.get(User, donor).email_normalized
    with pytest.raises(AuthError) as error:
        provision_admin(auth_database, data.model_copy(update={"email": donor_email}))
    assert error.value.code == "EMAIL_CONFLICT"
    with auth_database.sessions() as session:
        assert session.get(User, donor).role == "DONOR"
