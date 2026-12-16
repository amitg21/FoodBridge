from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from json import dumps
from threading import Barrier, Event, current_thread
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.auth import handle_auth_error
from app.api.v1.donations import get_donations, legacy_donation_router, router
from app.core.auth_security import AuthError, sign_access
from app.core.config import AuthSettings
from app.models import (
    AuditLog,
    Donation,
    FoodSafetyRecord,
    GeoFixtureSite,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
    OrganisationPrimaryLocation,
    User,
)
from app.schemas.donations import DonationFilters, DonationPatch
from app.schemas.organisations import VerificationRequest, VerificationSubmission
from app.schemas.supply_demand import DonationCreate
from app.services.auth import AuthService
from app.services.donations import DonationService
from app.services.organisations import OrganisationService

pytestmark = pytest.mark.mysql
PATH = "/api/v1/donations"
NOW = datetime(2035, 1, 1, 12, 0, 0, 123456, tzinfo=UTC)


@pytest.fixture
def world(auth_database, configured_auth_secret):
    app = FastAPI()
    settings = AuthSettings()
    app.state.auth = AuthService(auth_database, settings)
    app.add_exception_handler(AuthError, handle_auth_error)
    app.include_router(legacy_donation_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    db = auth_database
    time = [NOW]
    service = DonationService(db, clock=lambda: time[0])
    app.dependency_overrides[get_donations] = lambda: service
    with db.sessions.begin() as session:
        people = {}
        for label, role in (
            ("owner", "DONOR"),
            ("member", "DONOR"),
            ("other", "DONOR"),
            ("admin", "ADMIN"),
            ("unattached", "DONOR"),
            ("recipient", "RECIPIENT"),
            ("collector", "COLLECTOR"),
            ("disabled", "DONOR"),
        ):
            person = User(
                email_normalized=f"{uuid4().hex}@example.invalid",
                display_name=f"Synthetic {label}",
                role=role,
                password_hash="fixture-only",
                is_active=label != "disabled",
            )
            session.add(person)
            people[label] = person
        organisations = [
            Organisation(
                name=f"Synthetic donor {number}",
                type="DONOR",
                verification_status="VERIFIED",
            )
            for number in (1, 2)
        ]
        session.add_all(organisations)
        session.flush()
        actors = {label: person.id for label, person in people.items()}
        own, other = [org.id for org in organisations]
        for label, org_id, role in (
            ("owner", own, "OWNER"),
            ("member", own, "MEMBER"),
            ("other", other, "OWNER"),
        ):
            session.add(
                OrganisationMember(
                    user_id=actors[label], organisation_id=org_id, membership_role=role
                )
            )
        locations = [
            Location(
                organisation_id=org_id,
                label="Synthetic private label",
                address_private="Synthetic private address",
                latitude=Decimal("0.123456"),
                longitude=Decimal("1.234567"),
            )
            for org_id in (own, own, other)
        ]
        session.add_all(locations)
        session.flush()
        loc, alternate, foreign = [location.id for location in locations]

    def headers(actor="owner", key=None):
        now = datetime.now(UTC)
        result = {
            "Authorization": "Bearer "
            + sign_access(settings, actors[actor], now, now + timedelta(minutes=2))
        }
        if key is not None:
            result["Idempotency-Key"] = key
        return result

    try:
        with TestClient(app) as client:
            yield SimpleNamespace(
                client=client,
                db=db,
                time=time,
                service=service,
                actors=actors,
                own=own,
                other=other,
                loc=loc,
                alternate=alternate,
                foreign=foreign,
                headers=headers,
            )
    finally:
        with db.sessions.begin() as session:
            org_ids = [own, other]
            owned_pins = session.scalars(
                select(Location.geo_fixture_site_id).where(
                    Location.organisation_id.in_(org_ids),
                    Location.geo_fixture_site_id.startswith("pin-"),
                )
            ).all()
            donation_ids = select(Donation.id).where(Donation.donor_org_id.in_(org_ids))
            session.execute(
                delete(FoodSafetyRecord).where(
                    FoodSafetyRecord.donation_id.in_(donation_ids)
                )
            )
            session.execute(delete(Donation).where(Donation.donor_org_id.in_(org_ids)))
            session.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.user_id.in_(actors.values())
                )
            )
            session.execute(
                delete(AuditLog).where(AuditLog.actor_user_id.in_(actors.values()))
            )
            session.execute(
                delete(OrganisationPrimaryLocation).where(
                    OrganisationPrimaryLocation.organisation_id.in_(org_ids)
                )
            )
            session.execute(
                delete(Location).where(Location.organisation_id.in_(org_ids))
            )
            session.execute(
                delete(GeoFixtureSite).where(GeoFixtureSite.id.in_(owned_pins))
            )
            session.execute(
                delete(OrganisationMember).where(
                    OrganisationMember.organisation_id.in_(org_ids)
                )
            )
            session.execute(delete(Organisation).where(Organisation.id.in_(org_ids)))
            session.execute(delete(User).where(User.id.in_(actors.values())))


def payload(location):
    return {
        "location_id": location,
        "food_name": "Synthetic dish",
        "category": "COOKED_VEG",
        "total_servings": 10,
        "preparation_at": NOW.isoformat(),
        "collection_deadline": (NOW + timedelta(hours=2)).isoformat(),
        "safety": {
            "storage_requirement": "HOT_CONTROLLED",
            "handling_declaration": "Synthetic private note",
            "allergen_codes": ["MILK", "EGG"],
            "allergens_known": True,
            "attested": True,
        },
    }


def post(world, key="new", *, actor="owner", body=None):
    return world.client.post(
        PATH,
        headers=world.headers(actor, key),
        json=(payload(world.loc) if body is None else body),
    )


def test_showcase_publication_and_discovery_preserve_legacy_scope(world):
    body = payload(world.loc)
    items = [
        {"name": "Fictional stew", "category": "COOKED_VEG"},
        {"name": "Rice", "category": "COOKED_VEG"},
    ]
    synthetic = {
        "location_id": world.loc,
        "items": items,
        "collection_deadline": body["collection_deadline"],
    }
    path = f"{PATH}/synthetic"
    feed = f"{PATH}/discovery"
    context = "city_id=lake-city&origin=area&origin_area_id=lake-west"
    headers = world.headers(key="showcase")
    assert_error(
        world.client.post(path, headers=headers, json=synthetic), 404, "NOT_FOUND"
    )
    world.service.demo_mode = True
    assert_error(post(world, body=synthetic), 422, "INVALID_INPUT")
    assert_error(
        world.client.post(path, headers=headers, json=synthetic | {"safety": None}),
        422,
        "INVALID_INPUT",
    )
    wrong_location = world.client.post(
        path, headers=headers, json=synthetic | {"location_id": world.foreign}
    )
    assert_error(wrong_location, 404, "NOT_FOUND")
    assert_error(
        world.client.post(path, headers=headers, json=synthetic),
        409,
        "PRIMARY_PICKUP_LOCATION_REQUIRED",
    )
    OrganisationService(world.db).submit_verification(
        world.actors["owner"],
        UUID(world.own),
        "set-primary",
        VerificationSubmission(
            expected_verification_version=0,
            location_id=world.loc,
            fixture={
                "city_id": "lake-city",
                "area_id": "lake-west",
                "source": "real",
                "latitude": 23.24753,
                "longitude": 77.33859,
            },
        ),
    )
    created_response = world.client.post(path, headers=headers, json=synthetic)
    assert created_response.status_code == 201
    target = created_response.headers["Location"]
    donation_id = created_response.json()["id"]
    replay = world.client.post(path, headers=headers, json=synthetic)
    assert replay.content == created_response.content
    assert replay.headers["Idempotency-Replayed"] == "true"
    assert_error(post(world, key="showcase", body=body), 409, "IDEMPOTENCY_CONFLICT")
    legacy = created(world, key="declared")
    assert (
        world.client.get(legacy, headers=headers).json()["listing_kind"] == "DECLARED"
    )
    own = world.client.get(target, headers=headers).json()
    assert (own["listing_kind"], own["items"], own["status"]) == (
        "SYNTHETIC",
        items,
        "AVAILABLE",
    )
    assert {"total_servings", "safety", "preparation_at"}.isdisjoint(own)
    assert_error(
        world.client.patch(target, headers=headers, json={"preparation_at": None}),
        422,
        "INVALID_INPUT",
    )
    assert_error(
        world.client.patch(target, headers=headers, json={"listing_kind": "DECLARED"}),
        422,
        "INVALID_INPUT",
    )
    items[0]["name"] = "Fictional soup"
    updated = world.client.patch(target, headers=headers, json={"items": items})
    assert updated.status_code == 200
    assert updated.json()["items"] == items
    assert_error(world.client.get(feed, headers=headers), 422, "INVALID_INPUT")
    assert_error(
        world.client.get(f"{feed}?{context}", headers=headers), 403, "FORBIDDEN"
    )
    recipient_headers = world.headers("recipient")
    assert_error(
        world.client.get(f"{feed}?{context}", headers=recipient_headers),
        403,
        "FORBIDDEN",
    )
    with world.db.sessions.begin() as session:
        org = Organisation(
            name="Synthetic recipient", type="RECIPIENT", verification_status="VERIFIED"
        )
        session.add(org)
        session.flush()
        recipient_id = org.id
        session.add(
            OrganisationMember(
                user_id=world.actors["recipient"],
                organisation_id=recipient_id,
                membership_role="OWNER",
            )
        )
    try:
        listing = world.client.get(
            f"{feed}?{context}&limit=1&category=COOKED_VEG", headers=recipient_headers
        ).json()
        assert listing["total"] == 1
        assert listing["items"][0] == {
            "id": donation_id,
            "items": items,
            "donor_display_name": "Synthetic donor 1",
            "collection_deadline": "2035-01-01T14:00:00.123456Z",
            "geography": {
                "city_id": "lake-city",
                "area_id": "lake-west",
                "area_label": "West Landing",
                "marker": {"latitude": 23.25, "longitude": 77.35},
                "distance_band": "0–5 km",
            },
        }
        assert (
            world.client.get(
                f"{feed}/{donation_id}?{context}", headers=recipient_headers
            ).json()
            == listing["items"][0]
        )
        assert (
            world.client.get(
                f"{feed}?{context}&category=PACKAGED_FOOD", headers=recipient_headers
            ).json()["total"]
            == 0
        )
        assert_error(
            world.client.get(
                f"{feed}/{legacy.rsplit('/', 1)[-1]}?{context}",
                headers=recipient_headers,
            ),
            404,
            "NOT_FOUND",
        )
        assert_error(
            world.client.get(target, headers=recipient_headers), 403, "FORBIDDEN"
        )
        with world.db.sessions.begin() as session:
            row = session.get(Donation, donation_id)
            assert row.safety_record is None and row.total_servings is None
        mixed = items + [
            {"name": "Fictional chicken", "category": "COOKED_NON_VEG"},
            {"name": "Bread"},
        ]
        assert (
            world.client.patch(
                target, headers=headers, json={"items": mixed}
            ).status_code
            == 200
        )
        assert (
            world.client.get(
                f"{feed}?{context}&category=COOKED_VEG", headers=recipient_headers
            ).json()["total"]
            == 0
        )
        with world.db.sessions.begin() as session:
            row = session.get(Donation, donation_id)
            row.lifecycle = "CLOSED"
        assert_error(
            world.client.get(
                f"{feed}/{donation_id}?{context}", headers=recipient_headers
            ),
            404,
            "NOT_FOUND",
        )
        with world.db.sessions.begin() as session:
            session.get(Donation, donation_id).lifecycle = "OPEN"
        world.time[0] += timedelta(hours=2)
        expired_feed = world.client.get(f"{feed}?{context}", headers=recipient_headers)
        assert expired_feed.status_code == 200, expired_feed.text
        assert expired_feed.json()["total"] == 0
        world.time[0] = NOW + timedelta(minutes=1)
        cancelled = cancel(world, target)
        assert cancelled.status_code == 200
        assert cancel(world, target).content == cancelled.content
        assert_error(
            world.client.get(
                f"{feed}/{donation_id}?{context}", headers=recipient_headers
            ),
            404,
            "NOT_FOUND",
        )
    finally:
        with world.db.sessions.begin() as session:
            session.execute(
                delete(OrganisationMember).where(
                    OrganisationMember.organisation_id == recipient_id
                )
            )
            session.execute(delete(Organisation).where(Organisation.id == recipient_id))


def created(world, key="new", **kwargs):
    response = post(world, key, **kwargs)
    assert response.status_code == 201
    assert response.headers["Location"] == f"{PATH}/{response.json()['id']}"
    return response.headers["Location"]


def cancel(world, url, key="cancel", *, actor="owner"):
    return world.client.post(
        f"{url}/cancel", headers=world.headers(actor, key), json={}
    )


def assert_error(response, status, code):
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["details"] == []
    assert response.headers["Cache-Control"] == "no-store"


def audit_events(session, donation_id):
    return session.scalars(
        select(AuditLog)
        .where(AuditLog.entity_type == "donation", AuditLog.entity_id == donation_id)
        .order_by(AuditLog.created_at, AuditLog.id)
    ).all()


def test_unknown_preparation_round_trip_replay_and_attested_changes(world):
    body = payload(world.loc)
    body.pop("preparation_at")
    response = post(world, body=body)
    assert response.status_code == 201
    url = response.headers["Location"]
    donation_id = response.json()["id"]
    replay = post(world, body=body | {"preparation_at": None})
    assert replay.content == response.content
    assert replay.headers["Idempotency-Replayed"] == "true"

    read = world.client.get(url, headers=world.headers("member"))
    assert read.status_code == 200
    assert read.json()["preparation_at"] is None
    listing = world.client.get(PATH, headers=world.headers("member"))
    assert listing.json()["items"][0]["preparation_at"] is None

    def patch(**fields):
        return world.client.patch(url, headers=world.headers(), json=fields)

    assert_error(patch(preparation_at=NOW.isoformat()), 422, "INVALID_INPUT")
    world.time[0] += timedelta(minutes=1)
    current = patch(preparation_at=NOW.isoformat(), safety={"attested": True})
    assert current.status_code == 200
    assert current.json()["preparation_at"] == "2035-01-01T12:00:00.123456Z"
    assert current.json()["updated_at"] == current.json()["safety"]["donor_attested_at"]
    world.time[0] += timedelta(minutes=1)
    quantity = patch(total_servings=11)
    assert quantity.status_code == 200
    assert quantity.json()["preparation_at"] == current.json()["preparation_at"]
    assert (
        quantity.json()["safety"]["donor_attested_at"]
        == current.json()["safety"]["donor_attested_at"]
    )
    assert_error(patch(preparation_at=None), 422, "INVALID_INPUT")
    world.time[0] += timedelta(minutes=1)
    cleared = patch(preparation_at=None, safety={"attested": True})
    assert cleared.status_code == 200
    assert cleared.json()["preparation_at"] is None
    assert cleared.json()["updated_at"] == cleared.json()["safety"]["donor_attested_at"]
    assert patch(preparation_at=None).content == cleared.content

    with world.db.sessions() as session:
        assert session.get(Donation, donation_id).preparation_at is None
        events = audit_events(session, donation_id)
        assert len(events) == 4
        assert events[-1].sanitized_metadata["changed_fields"] == [
            "attested",
            "preparation_at",
        ]


def test_unknown_preparation_still_requires_future_deadline_and_food_declaration(world):
    body = payload(world.loc) | {"preparation_at": None}
    assert_error(
        post(world, body=body | {"collection_deadline": NOW.isoformat()}),
        422,
        "INVALID_INPUT",
    )
    assert_error(
        post(world, body=body | {"safety": body["safety"] | {"attested": False}}),
        422,
        "INVALID_INPUT",
    )
    response = post(world, body=body)
    assert response.status_code == 201
    assert post(world, body=body).headers["Idempotency-Replayed"] == "true"


def idempotency_row(session, world, key, operation):
    return session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.user_id == world.actors["owner"],
            IdempotencyKey.operation == operation,
            IdempotencyKey.key == sha256(key.encode("ascii")).digest(),
        )
    )


def test_receipts_match_persisted_timestamps_and_replay_after_edit_and_cancel(world):
    first = post(world)
    assert first.status_code == 201
    assert first.headers["Idempotency-Replayed"] == "false"
    assert first.headers["Cache-Control"] == "no-store"
    receipt = first.json()
    donation_id, url = receipt["id"], first.headers["Location"]
    assert receipt == {
        "id": donation_id,
        "lifecycle": "OPEN",
        "created_at": "2035-01-01T12:00:00.123456Z",
    }
    # Use the original 0005 wire shape and canonicalization for the persisted key.
    legacy_payload = payload(world.loc)
    legacy_payload["preparation_at"] = "2035-01-01T12:00:00.123456Z"
    legacy_payload["collection_deadline"] = "2035-01-01T14:00:00.123456Z"
    legacy_payload["safety"]["allergen_codes"] = ["EGG", "MILK"]
    legacy_bytes = dumps(
        {"organisation_id": world.own, "payload": legacy_payload},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    with world.db.sessions.begin() as session:
        saved = idempotency_row(session, world, "new", "donation.create")
        assert saved.request_digest == sha256(legacy_bytes).digest()

    world.time[0] += timedelta(minutes=1)
    edit = world.client.patch(
        url,
        headers=world.headers(),
        json={
            "food_name": "Updated synthetic dish",
            "location_id": world.alternate,
            "safety": {"attested": True},
        },
    )
    assert edit.status_code == 200
    assert edit.json()["safety"]["donor_attested_at"] == edit.json()["updated_at"]
    assert edit.json()["location_id"] == world.alternate
    world.time[0] += timedelta(minutes=1)
    stopped = cancel(world, url, key="new")
    assert stopped.status_code == 200
    assert stopped.headers["Idempotency-Replayed"] == "false"
    assert stopped.json() == {
        "id": donation_id,
        "lifecycle": "CANCELLED",
        "cancelled_at": "2035-01-01T12:02:00.123456Z",
    }
    # Both receipts remain replayable when current deadline checks would fail.
    world.time[0] = NOW + timedelta(hours=3)
    equivalent = payload(world.loc)
    equivalent["preparation_at"] = "2035-01-01T17:30:00.123456+05:30"
    equivalent["safety"]["allergen_codes"].reverse()
    replay = post(world, body=equivalent)
    assert (replay.status_code, replay.content, replay.headers["Location"]) == (
        201,
        first.content,
        url,
    )
    assert replay.headers["Idempotency-Replayed"] == "true"
    stopped_replay = cancel(world, url, key="new")
    assert (stopped_replay.status_code, stopped_replay.content) == (
        200,
        stopped.content,
    )
    assert stopped_replay.headers["Idempotency-Replayed"] == "true"
    assert_error(cancel(world, url), 409, "DONATION_STATE_CONFLICT")
    assert_error(
        post(world, body=payload(world.loc) | {"total_servings": 9}),
        409,
        "IDEMPOTENCY_CONFLICT",
    )

    with world.db.sessions() as session:
        donation = session.get(Donation, donation_id)
        events = audit_events(session, donation_id)
        assert [row.action for row in events] == [
            "DONATION_CREATED",
            "DONATION_UPDATED",
            "DONATION_CANCELLED",
        ]
        assert donation.created_at == events[0].created_at == NOW.replace(tzinfo=None)
        assert (
            donation.updated_at
            == events[2].created_at
            == (NOW + timedelta(minutes=2)).replace(tzinfo=None)
        )
        assert (
            donation.safety_record.updated_at
            == donation.safety_record.donor_attested_at
            == events[1].created_at
        )
        assert (donation.reserved_servings, donation.completed_servings) == (0, 0)
        assert events[0].sanitized_metadata == {
            "organisation_id": world.own,
            "to_lifecycle": "OPEN",
        }
        assert events[1].sanitized_metadata == {
            "organisation_id": world.own,
            "changed_fields": ["attested", "food_name", "location_id"],
        }
        assert events[2].sanitized_metadata == {
            "organisation_id": world.own,
            "from_lifecycle": "OPEN",
            "to_lifecycle": "CANCELLED",
            "reason_code": "OWNER_CANCELLED",
        }
        assert (
            idempotency_row(
                session, world, "new", "donation.create"
            ).safe_result_reference
            == events[0].id
        )
        assert (
            idempotency_row(
                session, world, "new", "donation.cancel"
            ).safe_result_reference
            == events[2].id
        )


@pytest.mark.parametrize(
    "actor", ["admin", "recipient", "collector", "member", "unattached", "disabled"]
)
def test_mutation_permission_matrix(world, actor):
    url = created(world)
    code = "FORBIDDEN"
    create_status = 403
    mutation_status = 403
    if actor == "unattached":
        mutation_status, code = 404, "NOT_FOUND"
    if actor == "disabled":
        create_status = mutation_status = 401
        code = "INVALID_CREDENTIALS"
    assert_error(
        post(world, actor=actor),
        create_status,
        "FORBIDDEN" if create_status == 403 else code,
    )
    assert_error(
        world.client.patch(
            url, headers=world.headers(actor), json={"total_servings": 11}
        ),
        mutation_status,
        code,
    )
    assert_error(cancel(world, url, actor=actor), mutation_status, code)


def test_successful_mutations_can_share_a_clock_tick_without_database_defaults(world):
    url = created(world)
    assert (
        world.client.patch(
            url,
            headers=world.headers(),
            json={
                "safety": {
                    "attested": True,
                    "handling_declaration": "Updated synthetic note",
                }
            },
        ).status_code
        == 200
    )
    cancelled = cancel(world, url)
    assert cancelled.status_code == 200
    assert cancel(world, url).content == cancelled.content
    with world.db.sessions() as session:
        row = session.get(Donation, url.split("/")[-1])
        tick = NOW.replace(tzinfo=None)
        assert (row.created_at, row.updated_at, row.safety_record.updated_at) == (
            tick,
            tick,
            tick,
        )
        assert {event.created_at for event in audit_events(session, row.id)} == {tick}


def test_read_scope_and_private_projections(world):
    own = created(world)
    other = created(world, actor="other", body=payload(world.foreign))
    for route in (PATH, own):
        assert_error(world.client.get(route), 401, "INVALID_CREDENTIALS")
        for actor in ("recipient", "collector"):
            assert_error(
                world.client.get(route, headers=world.headers(actor)), 403, "FORBIDDEN"
            )
        assert_error(
            world.client.get(route, headers=world.headers("disabled")),
            401,
            "INVALID_CREDENTIALS",
        )
    assert (
        world.client.get(PATH, headers=world.headers("unattached")).json()["items"]
        == []
    )
    assert_error(
        world.client.get(own, headers=world.headers("unattached")), 404, "NOT_FOUND"
    )
    for role in ("owner", "member", "admin"):
        detail = world.client.get(own, headers=world.headers(role))
        assert detail.status_code == 200
        assert detail.json()["safety"]["handling_declaration"] == (
            None if role == "admin" else "Synthetic private note"
        )
        listing = world.client.get(PATH, headers=world.headers(role))
        assert listing.status_code == 200
        assert listing.json()["total"] == (2 if role == "admin" else 1)
        assert all(
            "handling_declaration" not in item["safety"]
            for item in listing.json()["items"]
        )
        for response in (detail, listing):
            assert not {
                "address_private",
                "latitude",
                "longitude",
                "audit_logs",
                "label",
            }.intersection(response.text.split('"'))
            assert "Synthetic private address" not in response.text
    for target in (other, f"{PATH}/{uuid4()}"):
        for response in (
            world.client.get(target, headers=world.headers()),
            world.client.patch(
                target, headers=world.headers(), json={"total_servings": 11}
            ),
            cancel(world, target),
        ):
            assert_error(response, 404, "NOT_FOUND")
            assert response.json()["error"]["message"] == "Resource not found."
    for location in (world.foreign, str(uuid4())):
        assert_error(
            post(world, "bad-location", body=payload(location)), 404, "NOT_FOUND"
        )
        assert_error(
            world.client.patch(
                own, headers=world.headers(), json={"location_id": location}
            ),
            404,
            "NOT_FOUND",
        )


def test_all_mutations_require_a_valid_bearer_token(world):
    url = created(world)
    for headers in (
        {"Idempotency-Key": "anonymous"},
        {"Idempotency-Key": "anonymous", "Authorization": "Bearer invalid"},
    ):
        for response in (
            world.client.post(PATH, headers=headers, json=payload(world.loc)),
            world.client.patch(url, headers=headers, json={"total_servings": 12}),
            world.client.post(f"{url}/cancel", headers=headers, json={}),
        ):
            assert_error(response, 401, "INVALID_CREDENTIALS")


@pytest.mark.parametrize("state", ["PENDING", "REJECTED", "SUSPENDED"])
def test_nonverified_owners_can_read_history_but_cannot_write_or_replay(world, state):
    url = created(world)
    assert cancel(world, url).status_code == 200
    with world.db.sessions.begin() as session:
        session.get(Organisation, world.own).verification_status = state
    assert (
        world.client.get(url, headers=world.headers()).json()["lifecycle"]
        == "CANCELLED"
    )
    assert world.client.get(PATH, headers=world.headers("member")).json()["total"] == 1
    for response in (
        post(world),
        post(world, "other-key"),
        cancel(world, url),
        world.client.patch(url, headers=world.headers(), json={"total_servings": 11}),
    ):
        assert_error(response, 409, "ORGANISATION_STATE_CONFLICT")


@pytest.mark.parametrize("change", ["disable", "demote", "role"])
def test_replay_rechecks_account_and_permission(world, change):
    url = created(world)
    assert cancel(world, url).status_code == 200
    with world.db.sessions.begin() as session:
        actor = session.get(User, world.actors["owner"])
        if change == "disable":
            actor.is_active = False
        elif change == "role":
            actor.role = "RECIPIENT"
        else:
            session.scalar(
                select(OrganisationMember).where(OrganisationMember.user_id == actor.id)
            ).membership_role = "MEMBER"
    status, code = (
        (401, "INVALID_CREDENTIALS") if change == "disable" else (403, "FORBIDDEN")
    )
    assert_error(post(world), status, code)
    assert_error(cancel(world, url), status, code)


def test_unavailable_declaration_does_not_leak_out_of_scope(world):
    url = created(world)
    with world.db.sessions.begin() as session:
        session.execute(
            delete(FoodSafetyRecord).where(
                FoodSafetyRecord.donation_id == url.split("/")[-1]
            )
        )
    for target in (PATH, url):
        for actor in ("owner", "admin", "member"):
            assert_error(
                world.client.get(target, headers=world.headers(actor)),
                503,
                "DEPENDENCY_UNAVAILABLE",
            )
    assert_error(
        world.client.get(url, headers=world.headers("other")), 404, "NOT_FOUND"
    )
    assert world.client.get(PATH, headers=world.headers("other")).json()["total"] == 0
    assert_error(cancel(world, url), 503, "DEPENDENCY_UNAVAILABLE")


@pytest.mark.parametrize(
    "bad_headers",
    [
        [],
        [("Idempotency-Key", "bad key")],
        [
            ("Idempotency-Key", "first"),
            ("Idempotency-Key", "second"),
        ],
        [("Idempotency-Key", "x" * 129)],
    ],
)
def test_required_key_rejects_missing_malformed_and_duplicate_headers(
    world, bad_headers
):
    url = created(world)
    headers = [*world.headers().items(), *bad_headers]
    for endpoint, body in ((PATH, payload(world.loc)), (f"{url}/cancel", {})):
        assert_error(
            world.client.post(endpoint, headers=headers, json=body),
            422,
            "INVALID_INPUT",
        )


def test_validation_envelope_and_stream_body_limits(world):
    url = created(world)
    headers = world.headers(key="oversized") | {"Content-Type": "application/json"}
    for method, target in (("POST", PATH), ("PATCH", url)):
        from app.services.donation_photos import MAX_PHOTO_BASE64

        chunks = (
            part
            for part in (
                b" " * (MAX_PHOTO_BASE64 if method == "PATCH" else 0),
                b" " * 4096,
                b" " * 4096,
                b" ",
            )
            if part
        )
        assert_error(
            world.client.request(method, target, headers=headers, content=chunks),
            413,
            "REQUEST_TOO_LARGE",
        )
    for response in (
        world.client.post(PATH, headers=headers, content=b'{ "untrusted": '),
        post(
            world,
            "invalid",
            body=payload(world.loc) | {"donor_org_id": "must stay private"},
        ),
        world.client.post(f"{url}/cancel", headers=world.headers(key="bad-body")),
        world.client.post(f"{url}/cancel", headers=headers, content=b"null"),
        world.client.post(
            f"{url}/cancel", headers=headers, json={"reason": "must stay private"}
        ),
        world.client.get(f"{PATH}/not-a-uuid", headers=world.headers()),
        world.client.get(
            PATH, headers=world.headers(), params={"category": "cooked_veg"}
        ),
        world.client.get(PATH, headers=world.headers(), params={"offset": "10001"}),
        world.client.get(
            PATH, headers=world.headers(), params={"organisation_id": world.other}
        ),
    ):
        assert_error(response, 422, "INVALID_INPUT")
        assert "must stay private" not in response.text


def test_list_order_filters_totals_and_elapsed_flag(world):
    first = created(world)
    second = created(world, "second")
    third = created(
        world, "third", body=payload(world.loc) | {"category": "PACKAGED_FOOD"}
    )
    created(world, "foreign", actor="other", body=payload(world.foreign))
    assert cancel(world, third).status_code == 200
    world.time[0] = NOW + timedelta(hours=2)
    ids = sorted([first.split("/")[-1], second.split("/")[-1]], reverse=True)
    for offset in range(3):
        listing = world.client.get(
            PATH,
            headers=world.headers(),
            params={
                "limit": 1,
                "offset": offset,
                "lifecycle": "OPEN",
                "category": "COOKED_VEG",
            },
        ).json()
        assert (listing["limit"], listing["offset"], listing["total"]) == (1, offset, 2)
        assert [item["id"] for item in listing["items"]] == ids[offset : offset + 1]
        assert all(
            item["available_servings"] == 10 and item["deadline_elapsed"]
            for item in listing["items"]
        )
    result = world.client.get(
        PATH, headers=world.headers(), params={"category": "PACKAGED_FOOD"}
    ).json()
    assert result["items"][0]["lifecycle"] == "CANCELLED"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"lifecycle": "CLOSED"}, "DONATION_STATE_CONFLICT"),
        ({"lifecycle": "EXPIRED"}, "DONATION_STATE_CONFLICT"),
        ({"reserved_servings": 1}, "DONATION_QUANTITY_CONFLICT"),
        ({"completed_servings": 1}, "DONATION_QUANTITY_CONFLICT"),
    ],
)
def test_terminal_or_committed_donations_cannot_be_edited_or_cancelled(
    world, change, code
):
    url = created(world)
    donation_id = url.split("/")[-1]
    with world.db.sessions.begin() as session:
        for name, value in change.items():
            setattr(session.get(Donation, donation_id), name, value)
    assert_error(
        world.client.patch(url, headers=world.headers(), json={"total_servings": 11}),
        409,
        code,
    )
    assert_error(cancel(world, url), 409, code)
    with world.db.sessions() as session:
        assert len(audit_events(session, donation_id)) == 1
        assert idempotency_row(session, world, "cancel", "donation.cancel") is None


def test_expired_by_clock_donation_cannot_be_revived(world):
    url = created(world)
    world.time[0] = NOW + timedelta(hours=2)
    response = world.client.patch(
        url,
        headers=world.headers(),
        json={
            "collection_deadline": (NOW + timedelta(hours=3)).isoformat(),
            "safety": {"attested": True},
        },
    )
    assert_error(response, 409, "DONATION_STATE_CONFLICT")
    assert_error(cancel(world, url), 409, "DONATION_STATE_CONFLICT")
    assert world.client.get(url, headers=world.headers()).json()["lifecycle"] == "OPEN"


def test_attestation_no_op_and_quantity_timestamps(world):
    url = created(world)
    original = world.client.get(url, headers=world.headers()).json()
    world.time[0] += timedelta(minutes=5)

    def patch(body):
        return world.client.patch(url, headers=world.headers(), json=body)

    same = patch(
        {
            "food_name": " Synthetic dish ",
            "safety": {"attested": True, "allergen_codes": ["MILK", "EGG"]},
        }
    )
    assert same.status_code == 200
    assert same.json() == original
    assert_error(patch({"category": "PACKAGED_FOOD"}), 422, "INVALID_INPUT")
    assert_error(
        patch({"safety": {"attested": True, "allergens_known": False}}),
        422,
        "INVALID_INPUT",
    )
    quantity = patch({"total_servings": 12})
    assert quantity.status_code == 200
    updated = quantity.json()
    assert updated["updated_at"] != original["updated_at"]
    assert (
        updated["safety"]["donor_attested_at"]
        == original["safety"]["donor_attested_at"]
    )
    world.time[0] += timedelta(minutes=1)
    safety = patch(
        {"safety": {"attested": True, "allergens_known": False, "allergen_codes": []}}
    )
    assert safety.status_code == 200
    body = safety.json()
    assert (
        body["safety"]["donor_attested_at"]
        == body["updated_at"]
        != updated["updated_at"]
    )
    assert body["safety"]["allergens_known"] is False
    assert body["safety"]["allergen_codes"] == []
    with world.db.sessions() as session:
        events = audit_events(session, body["id"])
        assert [row.sanitized_metadata.get("changed_fields") for row in events] == [
            None,
            ["total_servings"],
            ["allergen_codes", "allergens_known", "attested"],
        ]


@pytest.mark.parametrize("model", [FoodSafetyRecord, AuditLog, IdempotencyKey])
def test_failed_creation_rolls_back_each_component_and_reuses_key(world, model):
    def reject(_mapper, _connection, _target):
        raise SQLAlchemyError("Synthetic write failure")

    event.listen(model, "before_insert", reject)
    try:
        assert_error(post(world), 503, "DEPENDENCY_UNAVAILABLE")
    finally:
        event.remove(model, "before_insert", reject)
    with world.db.sessions() as session:
        assert (
            session.scalar(
                select(Donation.id).where(Donation.donor_org_id == world.own)
            )
            is None
        )
        assert (
            session.scalar(
                select(AuditLog.id).where(
                    AuditLog.actor_user_id == world.actors["owner"]
                )
            )
            is None
        )
        assert idempotency_row(session, world, "new", "donation.create") is None
        # A declaration's restrictive FK would prevent it from surviving without its donation.
    assert post(world).status_code == 201


def test_failed_edit_and_cancel_roll_back_state_audit_and_key(world):
    url = created(world)
    world.time[0] += timedelta(minutes=1)
    original = world.client.get(url, headers=world.headers()).json()

    def reject(session, _context, _instances):
        if any(isinstance(row, AuditLog) for row in session.new):
            raise SQLAlchemyError("Synthetic audit failure")

    event.listen(Session, "before_flush", reject)
    try:
        assert_error(
            world.client.patch(
                url,
                headers=world.headers(),
                json={
                    "food_name": "Other synthetic dish",
                    "safety": {"attested": True},
                },
            ),
            503,
            "DEPENDENCY_UNAVAILABLE",
        )
        assert_error(cancel(world, url), 503, "DEPENDENCY_UNAVAILABLE")
    finally:
        event.remove(Session, "before_flush", reject)
    assert world.client.get(url, headers=world.headers()).json() == original
    with world.db.sessions() as session:
        assert len(audit_events(session, original["id"])) == 1
        assert idempotency_row(session, world, "cancel", "donation.cancel") is None
    assert cancel(world, url).status_code == 200


@pytest.mark.parametrize(
    "flaw",
    [
        "entity_type",
        "target",
        "actor",
        "timestamp",
        "missing",
        "malformed_metadata",
        "missing_lifecycle",
    ],
)
def test_inconsistent_creation_receipt_references_fail_safely(world, flaw):
    created(world)
    with world.db.sessions.begin() as session:
        saved = idempotency_row(session, world, "new", "donation.create")
        audit = session.get(AuditLog, saved.safe_result_reference)
        if flaw == "entity_type":
            audit.entity_type = "organisation"
        elif flaw == "target":
            audit.entity_id = str(uuid4())
        elif flaw == "actor":
            audit.actor_user_id = world.actors["member"]
        elif flaw == "timestamp":
            audit.created_at += timedelta(microseconds=1)
        elif flaw == "missing":
            saved.safe_result_reference = str(uuid4())
        elif flaw == "missing_lifecycle":
            audit.sanitized_metadata = {"organisation_id": world.own}
        else:
            audit.sanitized_metadata = {
                "organisation_id": world.own,
                "to_lifecycle": "CANCELLED",
            }
    assert_error(post(world), 503, "DEPENDENCY_UNAVAILABLE")


def test_cancel_key_binds_target_and_checks_audit_reference(world):
    first = created(world)
    second = created(world, "second")
    assert cancel(world, first).status_code == 200
    assert_error(cancel(world, second), 409, "IDEMPOTENCY_CONFLICT")
    with world.db.sessions.begin() as session:
        saved = idempotency_row(session, world, "cancel", "donation.cancel")
        session.get(AuditLog, saved.safe_result_reference).entity_id = second.split(
            "/"
        )[-1]
    assert_error(cancel(world, first), 503, "DEPENDENCY_UNAVAILABLE")
    assert (
        world.client.get(second, headers=world.headers()).json()["lifecycle"] == "OPEN"
    )


def test_expired_key_uses_fresh_attempt_rules(world):
    first = created(world)
    assert cancel(world, first).status_code == 200
    world.time[0] = NOW + timedelta(hours=24)
    assert_error(cancel(world, first), 409, "DONATION_STATE_CONFLICT")
    assert_error(
        post(world), 422, "INVALID_INPUT"
    )  # The old publication window elapsed.
    fresh = payload(world.loc) | {
        "preparation_at": world.time[0].isoformat(),
        "collection_deadline": (world.time[0] + timedelta(hours=1)).isoformat(),
    }
    second = post(world, body=fresh)
    assert second.status_code == 201
    assert second.headers["Idempotency-Replayed"] == "false"
    assert second.headers["Location"] != first


def test_concurrent_identical_creates_commit_only_one_of_each(world):
    start = Barrier(2, timeout=5)
    data = DonationCreate.model_validate(payload(world.loc))
    owner = world.actors["owner"]

    def create():
        start.wait()
        return world.service.create(owner, "race-key", data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = [pool.submit(create) for _ in range(2)]
        one, two = first.result(timeout=10), second.result(timeout=10)
    assert one[0] == two[0]
    assert {one[1], two[1]} == {False, True}
    with world.db.sessions() as session:
        donations = session.scalars(
            select(Donation).where(Donation.donor_org_id == world.own)
        ).all()
        assert [row.id for row in donations] == [str(one[0].id)]
        declarations = session.scalars(
            select(FoodSafetyRecord.id).where(
                FoodSafetyRecord.donation_id == donations[0].id
            )
        ).all()
        assert len(declarations) == 1
        events = audit_events(session, donations[0].id)
        assert [event.action for event in events] == ["DONATION_CREATED"]
        keys = session.scalars(
            select(IdempotencyKey).where(
                IdempotencyKey.user_id == owner,
                IdempotencyKey.operation == "donation.create",
            )
        ).all()
        assert len(keys) == 1
        assert keys[0].safe_result_reference == events[0].id
        assert keys[0].expires_at > NOW.replace(tzinfo=None)


def run_contended(world, first, second, *, waiting_on):
    """Hold the first writer's transaction until the second reaches its lock query."""
    paused, waiting, release = Event(), Event(), Event()
    leader, follower = [], []

    def pause(session, _context, _instances):
        if leader and current_thread() is leader[0] and not paused.is_set():
            assert session.new or session.dirty
            paused.set()
            assert release.wait(timeout=5)

    def reach_lock(
        _connection, _cursor, statement, _parameters, _context, _executemany
    ):
        if follower and current_thread() is follower[0]:
            if waiting_on in statement.lower() and "FOR UPDATE" in statement.upper():
                waiting.set()

    def work(thread, call):
        thread.append(current_thread())
        return call()

    event.listen(Session, "before_flush", pause)
    event.listen(world.db.engine, "before_cursor_execute", reach_lock)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            before = pool.submit(work, leader, first)
            try:
                assert paused.wait(timeout=5), "First write did not reach flush"
                after = pool.submit(work, follower, second)
                assert waiting.wait(timeout=5), "Second write did not reach its lock"
            finally:
                release.set()
            return before.result(timeout=10), after
    finally:
        event.remove(Session, "before_flush", pause)
        event.remove(world.db.engine, "before_cursor_execute", reach_lock)


@pytest.mark.parametrize("same_field", [False, True])
def test_concurrent_edits_merge_or_apply_last_successful_write(world, same_field):
    donation_id = UUID(created(world).split("/")[-1])
    owner = world.actors["owner"]
    world.time[0] += timedelta(minutes=1)
    first = DonationPatch(location_id=UUID(world.alternate))
    second = (
        DonationPatch(location_id=UUID(world.loc))
        if same_field
        else DonationPatch(total_servings=15)
    )
    early, late = run_contended(
        world,
        lambda: world.service.update(owner, donation_id, first),
        lambda: world.service.update(owner, donation_id, second),
        waiting_on="from users",
    )
    final = late.result(timeout=10)
    assert str(early.location_id) == world.alternate
    assert str(final.location_id) == (world.loc if same_field else world.alternate)
    assert final.total_servings == (10 if same_field else 15)
    assert final.safety.donor_attested_at == NOW
    with world.db.sessions() as session:
        events = audit_events(session, str(donation_id))
        assert sum(event.action == "DONATION_UPDATED" for event in events) == 2


def test_location_moves_lock_distinct_location_ids_in_order(world):
    donation_id = UUID(created(world).split("/")[-1])
    locks = []

    def collect(_connection, _cursor, statement, parameters, _context, _executemany):
        if "FROM locations" in statement and "FOR UPDATE" in statement.upper():
            locks.extend(parameters.values())

    event.listen(world.db.engine, "before_cursor_execute", collect)
    try:
        world.service.update(
            world.actors["owner"],
            donation_id,
            DonationPatch(location_id=UUID(world.alternate)),
        )
    finally:
        event.remove(world.db.engine, "before_cursor_execute", collect)
    assert locks == sorted([world.loc, world.alternate])


@pytest.mark.parametrize("cancel_first", [False, True])
def test_cancellation_and_editing_resolve_under_actor_lock(world, cancel_first):
    donation_id = UUID(created(world).split("/")[-1])
    owner = world.actors["owner"]
    world.time[0] += timedelta(minutes=1)

    def stop():
        return world.service.cancel(owner, donation_id, "cancel-race")

    def edit():
        return world.service.update(
            owner, donation_id, DonationPatch(total_servings=11)
        )

    _, later = run_contended(
        world,
        stop if cancel_first else edit,
        edit if cancel_first else stop,
        waiting_on="from users",
    )
    if cancel_first:
        with pytest.raises(AuthError) as conflict:
            later.result(timeout=10)
        assert conflict.value.code == "DONATION_STATE_CONFLICT"
    else:
        receipt, replayed = later.result(timeout=10)
        assert receipt.lifecycle == "CANCELLED" and not replayed
    row = world.service.get(owner, donation_id)
    assert row.lifecycle == "CANCELLED"
    assert row.total_servings == (10 if cancel_first else 11)
    with world.db.sessions() as session:
        events = audit_events(session, str(donation_id))
        assert sum(event.action == "DONATION_CANCELLED" for event in events) == 1
        assert sum(event.action == "DONATION_UPDATED" for event in events) == (
            0 if cancel_first else 1
        )


def test_waiting_donation_write_rechecks_organisation_after_suspension(world):
    donation_id = UUID(created(world).split("/")[-1])

    def suspend():
        return OrganisationService(world.db).verify(
            world.actors["admin"],
            UUID(world.own),
            "suspend-mutation-race",
            VerificationRequest(
                action="SUSPEND",
                expected_status="VERIFIED",
                expected_version=0,
                reason="POLICY_CONCERN",
            ),
        )

    result, mutation = run_contended(
        world,
        suspend,
        lambda: world.service.update(
            world.actors["owner"], donation_id, DonationPatch(total_servings=11)
        ),
        waiting_on="from organisations",
    )
    assert result.verification_status == "SUSPENDED"
    with pytest.raises(AuthError) as caught:
        mutation.result(timeout=10)
    assert caught.value.code == "ORGANISATION_STATE_CONFLICT"
    assert world.service.get(world.actors["owner"], donation_id).total_servings == 10


def test_list_count_and_page_use_same_snapshot_when_an_insert_commits(world):
    created(world)
    counted, inserted = Event(), Event()
    reader = []

    def after_count(
        _connection, _cursor, statement, _parameters, _context, _executemany
    ):
        if (
            reader
            and current_thread() is reader[0]
            and "count(*)" in statement.lower()
            and "FROM donations" in statement
        ):
            counted.set()
            assert inserted.wait(timeout=5)

    def list_rows():
        reader.append(current_thread())
        return world.service.list(world.actors["owner"], DonationFilters())

    event.listen(world.db.engine, "after_cursor_execute", after_count)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(list_rows)
            try:
                assert counted.wait(timeout=5)
                world.service.create(
                    world.actors["owner"],
                    "insert-between-reads",
                    DonationCreate.model_validate(payload(world.loc)),
                )
            finally:
                inserted.set()
            page = result.result(timeout=10)
        assert page.total == len(page.items) == 1
    finally:
        event.remove(world.db.engine, "after_cursor_execute", after_count)
    assert world.service.list(world.actors["owner"], DonationFilters()).total == 2
