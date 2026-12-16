from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from json import loads
from threading import Barrier, Event, current_thread
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select
from sqlalchemy.exc import SQLAlchemyError
from test_food_requests import NOW, PATH, assert_error, payload

from app.api.v1.auth import handle_auth_error
from app.api.v1.food_requests import get_food_requests, router
from app.api.v1.organisations import legacy_locations_router
from app.api.v1.organisations import router as organisations_router
from app.core.auth_security import AuthError, sign_access
from app.core.config import AuthSettings
from app.models import (
    AuditLog,
    FoodRequest,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
    User,
)
from app.schemas.food_requests import FoodRequestFilters, FoodRequestPatch
from app.schemas.organisations import VerificationRequest
from app.schemas.supply_demand import FoodRequestCreate
from app.services import food_requests
from app.services.auth import AuthService
from app.services.organisations import VERIFICATION_OPERATION, OrganisationService

pytestmark = pytest.mark.mysql


@pytest.fixture
def world(auth_database, configured_auth_secret):
    db = auth_database
    settings = AuthSettings()
    api = FastAPI()
    api.state.auth = AuthService(db, settings)
    api.add_exception_handler(AuthError, handle_auth_error)
    api.include_router(router, prefix="/api/v1")
    api.include_router(organisations_router, prefix="/api/v1")
    api.include_router(legacy_locations_router, prefix="/api/v1")
    clock = [NOW]
    service = food_requests.FoodRequestService(db, clock=lambda: clock[0])
    api.dependency_overrides[get_food_requests] = lambda: service
    with db.sessions.begin() as session:
        roles = {
            "owner": "RECIPIENT",
            "peer": "RECIPIENT",
            "member": "RECIPIENT",
            "other": "RECIPIENT",
            "unattached": "RECIPIENT",
            "disabled": "RECIPIENT",
            "admin": "ADMIN",
            "donor": "DONOR",
            "collector": "COLLECTOR",
        }
        people = {
            label: User(
                email_normalized=f"{uuid4().hex}@example.invalid",
                display_name="Synthetic request test",
                role=role,
                password_hash="fixture-only",
                is_active=label != "disabled",
            )
            for label, role in roles.items()
        }
        organisations = [
            Organisation(
                name="Synthetic recipient",
                type="RECIPIENT",
                verification_status="VERIFIED",
            )
            for _ in range(2)
        ]
        session.add_all([*people.values(), *organisations])
        session.flush()
        actors = {label: row.id for label, row in people.items()}
        own, foreign_org = [org.id for org in organisations]
        for label in ("owner", "peer", "member", "other", "disabled"):
            session.add(
                OrganisationMember(
                    user_id=actors[label],
                    organisation_id=foreign_org if label == "other" else own,
                    membership_role="MEMBER" if label == "member" else "OWNER",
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
            for org_id in (own, own, own, foreign_org)
        ]
        session.add_all(locations)
        session.flush()
        loc, alternate, third, foreign = [row.id for row in locations]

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
        with TestClient(api) as client:
            yield SimpleNamespace(
                db=db,
                client=client,
                service=service,
                clock=clock,
                actors=actors,
                own=own,
                foreign_org=foreign_org,
                loc=loc,
                alternate=alternate,
                third=third,
                foreign=foreign,
                headers=headers,
            )
    finally:
        with db.sessions.begin() as session:
            for model, column, values in (
                (FoodRequest, FoodRequest.recipient_org_id, [own, foreign_org]),
                (IdempotencyKey, IdempotencyKey.user_id, actors.values()),
                (AuditLog, AuditLog.actor_user_id, actors.values()),
                (Location, Location.organisation_id, [own, foreign_org]),
                (
                    OrganisationMember,
                    OrganisationMember.organisation_id,
                    [own, foreign_org],
                ),
                (Organisation, Organisation.id, [own, foreign_org]),
                (User, User.id, actors.values()),
            ):
                session.execute(delete(model).where(column.in_(values)))


def post(world, key="create", *, actor="owner", body=None):
    return world.client.post(
        PATH,
        headers=world.headers(actor, key),
        json=payload(world.loc) if body is None else body,
    )


def created(world, key="create", **kwargs):
    result = post(world, key, **kwargs)
    assert result.status_code == 201, result.text
    assert result.headers["Location"] == f"{PATH}/{result.json()['id']}"
    return result


def patch(world, url, body, *, actor="owner"):
    return world.client.patch(url, json=body, headers=world.headers(actor))


def cancel(world, url, key="cancel", *, actor="owner"):
    return world.client.post(
        f"{url}/cancel", json={}, headers=world.headers(actor, key)
    )


def audit(session, target):
    return session.scalars(
        select(AuditLog).where(
            AuditLog.entity_type == "food_request", AuditLog.entity_id == target
        )
    ).all()


def key_row(session, world, key, operation):
    return session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.user_id == world.actors["owner"],
            IdempotencyKey.operation == operation,
            IdempotencyKey.key == sha256(key.encode("ascii")).digest(),
        )
    )


def assert_replay(initial, replay):
    assert replay.status_code == initial.status_code
    assert replay.content == initial.content
    assert replay.headers.get("Location") == initial.headers.get("Location")
    assert initial.headers["Idempotency-Replayed"] == "false"
    assert replay.headers["Idempotency-Replayed"] == "true"


def test_create_patch_cancel_and_exact_replay_with_same_clock_tick(world):
    original = payload(world.loc) | {"max_distance_km": 99999.999}
    first = created(world, body=original)
    target = first.json()["id"]
    url = first.headers["Location"]
    d = world.client.get(url, headers=world.headers())
    assert d.status_code == 200
    assert loads(d.content, parse_float=Decimal)["max_distance_km"] == Decimal(
        "99999.999"
    )
    assert (
        d.json()["created_at"] == d.json()["updated_at"] == first.json()["created_at"]
    )
    assert d.json()["remaining_capacity_servings"] == 12
    assert d.json()["reserved_servings"] == d.json()["completed_servings"] == 0
    moved = patch(
        world,
        url,
        {
            "location_id": world.alternate,
            "requested_servings": 23,
            "capacity_servings": 13,
        },
    )
    assert moved.status_code == 200
    assert moved.json()["remaining_capacity_servings"] == 13
    assert moved.json()["updated_at"] == first.json()["created_at"]
    again = post(world, body=original)
    assert_replay(first, again)
    stopped = cancel(world, url)
    assert stopped.status_code == 200
    assert stopped.json()["cancelled_at"] == first.json()["created_at"]
    world.clock[0] += timedelta(hours=1)
    assert_replay(first, post(world, body=original))
    assert_replay(stopped, cancel(world, url))
    assert_error(cancel(world, url, "fresh-key"), 409, "REQUEST_STATE_CONFLICT")
    with world.db.sessions() as session:
        row = session.get(FoodRequest, target)
        records = {item.action: item for item in audit(session, target)}
        assert row.created_at == row.updated_at == NOW.replace(tzinfo=None)
        assert row.location_id == world.alternate
        assert row.lifecycle == "CANCELLED" and row.open_slot is None
        assert set(records) == {
            "FOOD_REQUEST_CREATED",
            "FOOD_REQUEST_UPDATED",
            "FOOD_REQUEST_CANCELLED",
        }
        assert records["FOOD_REQUEST_UPDATED"].sanitized_metadata == {
            "organisation_id": world.own,
            "changed_fields": [
                "capacity_servings",
                "location_id",
                "requested_servings",
            ],
        }
        assert records["FOOD_REQUEST_CANCELLED"].sanitized_metadata == {
            "organisation_id": world.own,
            "from_lifecycle": "OPEN",
            "to_lifecycle": "CANCELLED",
            "reason_code": "OWNER_CANCELLED",
        }
        assert (
            key_row(
                session, world, "cancel", food_requests.CANCEL
            ).safe_result_reference
            == records["FOOD_REQUEST_CANCELLED"].id
        )
        assert all(item.created_at == row.created_at for item in records.values())


@pytest.mark.parametrize(
    "actor,status,code",
    [
        ("member", 403, "FORBIDDEN"),
        ("admin", 403, "FORBIDDEN"),
        ("donor", 403, "FORBIDDEN"),
        ("collector", 403, "FORBIDDEN"),
        ("disabled", 401, "INVALID_CREDENTIALS"),
        ("unattached", 403, "FORBIDDEN"),
    ],
)
def test_mutation_authorization(world, actor, status, code):
    url = created(world).headers["Location"]
    assert_error(post(world, actor=actor), status, code)
    for result in (
        patch(world, url, {"capacity_servings": 9}, actor=actor),
        cancel(world, url, actor=actor),
    ):
        scoped = (404, "NOT_FOUND") if actor == "unattached" else (status, code)
        assert_error(result, *scoped)


def test_bearer_and_exact_key_headers(world):
    url = created(world).headers["Location"]
    assert_error(world.client.get(url), 401, "INVALID_CREDENTIALS")
    assert world.client.get(url).headers["WWW-Authenticate"] == "Bearer"
    for path, body in ((PATH, payload(world.loc)), (f"{url}/cancel", {})):
        for keys in (
            [],
            [("Idempotency-Key", "invalid space")],
            [("Idempotency-Key", "a")] * 2,
        ):
            headers = list(world.headers().items()) + keys
            assert_error(
                world.client.post(path, json=body, headers=headers),
                422,
                "INVALID_INPUT",
            )


def test_scoped_projection_and_private_location_denial(world):
    url = created(world).headers["Location"]
    first = world.client.get(url, headers=world.headers())
    assert first.status_code == 200
    for actor in ("member", "admin"):
        response = world.client.get(url, headers=world.headers(actor))
        assert response.status_code == 200 and response.content == first.content
    assert set(first.json()) == {
        *payload(world.loc),
        "id",
        "recipient_org_id",
        "lifecycle",
        "reserved_servings",
        "completed_servings",
        "remaining_capacity_servings",
        "availability_not_started",
        "availability_elapsed",
        "created_at",
        "updated_at",
    }
    assert "Synthetic private" not in first.text
    assert_error(
        world.client.get(
            f"/api/v1/locations/{world.loc}", headers=world.headers("admin")
        ),
        404,
        "NOT_FOUND",
    )
    for actor in ("other", "unattached"):
        assert_error(
            world.client.get(url, headers=world.headers(actor)), 404, "NOT_FOUND"
        )
        assert world.client.get(PATH, headers=world.headers(actor)).json()["total"] == 0
    for actor in ("donor", "collector"):
        for path in (PATH, url):
            assert_error(
                world.client.get(path, headers=world.headers(actor)), 403, "FORBIDDEN"
            )
    for absent in (url, f"{PATH}/{uuid4()}"):
        assert_error(
            patch(world, absent, {"urgency": "MEDIUM"}, actor="other"), 404, "NOT_FOUND"
        )
        assert_error(cancel(world, absent, actor="other"), 404, "NOT_FOUND")
    for loc in (world.foreign, str(uuid4())):
        assert_error(post(world, "missing", body=payload(loc)), 404, "NOT_FOUND")
        assert_error(patch(world, url, {"location_id": loc}), 404, "NOT_FOUND")


@pytest.mark.parametrize("state", ["PENDING", "REJECTED", "SUSPENDED"])
def test_nonverified_owner_historical_reads_and_replay_denial(world, state):
    url = created(world).headers["Location"]
    with world.db.sessions.begin() as session:
        session.get(Organisation, world.own).verification_status = state
    assert world.client.get(url, headers=world.headers()).status_code == 200
    for result in (
        post(world),
        patch(world, url, {"urgency": "LOW"}),
        cancel(world, url),
    ):
        assert_error(result, 409, "ORGANISATION_STATE_CONFLICT")
    assert_error(
        patch(world, f"{PATH}/{uuid4()}", {"urgency": "LOW"}), 404, "NOT_FOUND"
    )


@pytest.mark.parametrize(
    "loss,status,code",
    [
        ("role", 403, "FORBIDDEN"),
        ("member", 403, "FORBIDDEN"),
        ("scope", 404, "NOT_FOUND"),
        ("disabled", 401, "INVALID_CREDENTIALS"),
    ],
)
def test_replay_rechecks_actor_and_scope(world, loss, status, code):
    url = created(world).headers["Location"]
    assert cancel(world, url).status_code == 200
    with world.db.sessions.begin() as session:
        actor = session.get(User, world.actors["owner"])
        membership = session.scalar(
            select(OrganisationMember).where(OrganisationMember.user_id == actor.id)
        )
        if loss == "role":
            actor.role = "DONOR"
        elif loss == "disabled":
            actor.is_active = False
        elif loss == "member":
            membership.membership_role = "MEMBER"
        else:
            membership.organisation_id = world.foreign_org
    assert_error(post(world), status, code)
    assert_error(cancel(world, url), status, code)


def test_list_filters_order_totals_and_clock_boundaries(world):
    future = payload(world.loc) | {
        "availability_start": (NOW + timedelta(hours=1)).isoformat()
    }
    first = created(world, body=future).json()["id"]
    second = created(
        world, "second", body=payload(world.alternate) | {"urgency": "LOW"}
    ).json()["id"]
    created(world, "other", actor="other", body=payload(world.foreign))
    headers = world.headers()
    p = world.client.get(PATH, headers=headers).json()
    assert (p["total"], p["limit"], p["offset"]) == (2, 20, 0)
    assert [item["id"] for item in p["items"]] == sorted([first, second], reverse=True)
    page = world.client.get(
        PATH + "?limit=1&offset=1&lifecycle=OPEN&urgency=HIGH", headers=headers
    )
    assert page.json() == {"items": [], "total": 1, "limit": 1, "offset": 1}
    assert world.client.get(PATH, headers=world.headers("admin")).json()["total"] >= 3
    url = f"{PATH}/{first}"
    assert world.client.get(url, headers=headers).json()["availability_not_started"]
    assert_error(
        post(world, "duplicate", body=payload(world.loc)), 409, "OPEN_REQUEST_CONFLICT"
    )
    world.clock[0] = NOW + timedelta(hours=1)
    assert not world.client.get(url, headers=headers).json()["availability_not_started"]
    world.clock[0] = NOW + timedelta(days=2)
    d = world.client.get(url, headers=headers).json()
    assert d["availability_elapsed"] and d["lifecycle"] == "OPEN"
    new_window = payload(world.loc) | {
        "availability_end": (NOW + timedelta(days=3)).isoformat()
    }
    assert_error(
        post(world, "blocked-by-elapsed", body=new_window), 409, "OPEN_REQUEST_CONFLICT"
    )
    assert_error(
        post(world, "end-equality", body=payload(world.third)), 422, "INVALID_INPUT"
    )
    assert_error(
        patch(world, url, {"availability_end": new_window["availability_end"]}),
        409,
        "REQUEST_STATE_CONFLICT",
    )
    assert_error(cancel(world, url), 409, "REQUEST_STATE_CONFLICT")
    for query in (
        "urgency=high",
        "lifecycle=open",
        "limit=101",
        "offset=10001",
        "recipient_org_id=foo",
    ):
        assert_error(
            world.client.get(f"{PATH}?{query}", headers=headers), 422, "INVALID_INPUT"
        )


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("lifecycle", "CLOSED", "REQUEST_STATE_CONFLICT"),
        ("lifecycle", "EXPIRED", "REQUEST_STATE_CONFLICT"),
        ("reserved_servings", 1, "REQUEST_QUANTITY_CONFLICT"),
        ("completed_servings", 1, "REQUEST_QUANTITY_CONFLICT"),
    ],
)
def test_state_and_quantity_guards(world, field, value, code):
    receipt = created(world)
    with world.db.sessions.begin() as session:
        setattr(session.get(FoodRequest, receipt.json()["id"]), field, value)
    url = receipt.headers["Location"]
    assert_error(patch(world, url, {"urgency": "LOW"}), 409, code)
    assert_error(cancel(world, url), 409, code)


def test_precision_fingerprint_and_semantic_no_op(world):
    first = created(world)
    url = first.headers["Location"]
    alternate = payload(world.loc) | {
        "max_distance_km": 1.0,
        "availability_start": (NOW - timedelta(hours=1))
        .astimezone(timezone(timedelta(hours=5, minutes=30)))
        .isoformat(),
        "excluded_allergens": ["EGG", "MILK"],
    }
    assert_replay(first, post(world, body=alternate))
    assert_error(
        post(world, body=alternate | {"max_distance_km": 1.001}),
        409,
        "IDEMPOTENCY_CONFLICT",
    )
    world.clock[0] += timedelta(seconds=2)
    no_op = patch(world, url, alternate)
    assert no_op.status_code == 200
    assert no_op.json()["updated_at"] == first.json()["created_at"]
    assert_error(patch(world, url, {"capacity_servings": 21}), 422, "INVALID_INPUT")
    assert_error(
        patch(world, url, {"availability_end": alternate["availability_start"]}),
        422,
        "INVALID_INPUT",
    )
    changed = patch(world, url, {"max_distance_km": 0.001})
    assert changed.status_code == 200
    assert loads(changed.content, parse_float=Decimal)["max_distance_km"] == Decimal(
        "0.001"
    )
    with world.db.sessions() as session:
        rows = audit(session, first.json()["id"])
        assert len(rows) == 2
        update = next(row for row in rows if row.action == "FOOD_REQUEST_UPDATED")
        assert update.sanitized_metadata == {
            "organisation_id": world.own,
            "changed_fields": ["max_distance_km"],
        }


def test_move_conflict_and_repeated_terminal_history_preserve_slots(world):
    first = created(world)
    second = created(world, "other-location", body=payload(world.alternate))
    url = first.headers["Location"]
    current = world.client.get(url, headers=world.headers()).content
    assert_error(
        patch(world, url, {"location_id": world.alternate}),
        409,
        "OPEN_REQUEST_CONFLICT",
    )
    assert world.client.get(url, headers=world.headers()).content == current
    with world.db.sessions() as session:
        assert len(audit(session, first.json()["id"])) == 1
        assert session.get(FoodRequest, first.json()["id"]).open_slot == 1
    assert cancel(world, second.headers["Location"], "stop-second").status_code == 200
    assert patch(world, url, {"location_id": world.alternate}).status_code == 200
    assert cancel(world, url).status_code == 200
    assert (
        created(world, "after-cancel", body=payload(world.alternate)).status_code == 201
    )


def test_create_replay_checks_current_location_ownership(world):
    first = created(world)
    url = first.headers["Location"]
    assert patch(world, url, {"location_id": world.alternate}).status_code == 200
    with world.db.sessions.begin() as session:
        session.get(Location, world.loc).organisation_id = world.foreign_org
    assert_replay(first, post(world))
    with world.db.sessions.begin() as session:
        session.get(Location, world.alternate).organisation_id = world.foreign_org
    assert_error(post(world), 404, "NOT_FOUND")


@pytest.mark.parametrize(
    "operation,model",
    [
        ("create", FoodRequest),
        ("create", AuditLog),
        ("create", IdempotencyKey),
        ("patch", AuditLog),
        ("cancel", IdempotencyKey),
    ],
)
def test_failed_mutations_roll_back_and_leave_key_reusable(world, operation, model):
    if operation != "create":
        receipt = created(world)
        before = world.client.get(
            receipt.headers["Location"], headers=world.headers()
        ).content

    def mutate():
        if operation == "create":
            return post(world)
        if operation == "patch":
            return patch(world, receipt.headers["Location"], {"urgency": "LOW"})
        return cancel(world, receipt.headers["Location"])

    def fail(_mapper, _connection, _target):
        raise SQLAlchemyError("forced persistence failure")

    event.listen(model, "before_insert", fail)
    try:
        assert_error(mutate(), 503, "DEPENDENCY_UNAVAILABLE")
    finally:
        event.remove(model, "before_insert", fail)
    with world.db.sessions() as session:
        rows = session.scalars(
            select(FoodRequest).where(FoodRequest.recipient_org_id == world.own)
        ).all()
        if operation == "create":
            assert rows == []
            assert key_row(session, world, "create", food_requests.CREATE) is None
            assert (
                session.scalars(
                    select(AuditLog).where(
                        AuditLog.actor_user_id == world.actors["owner"]
                    )
                ).all()
                == []
            )
        else:
            assert len(audit(session, rows[0].id)) == 1
            assert key_row(session, world, "cancel", food_requests.CANCEL) is None
    if operation != "create":
        assert (
            world.client.get(
                receipt.headers["Location"], headers=world.headers()
            ).content
            == before
        )
    assert mutate().status_code == (201 if operation == "create" else 200)


@pytest.mark.parametrize("operation", ["create", "move"])
def test_actual_generated_unique_constraint_is_translated(
    world, monkeypatch, operation
):
    first = created(world)
    monkeypatch.setattr(
        food_requests, "require_free_slot", lambda *_args, **_kwargs: None
    )
    if operation == "create":
        assert_error(post(world, "actual-constraint"), 409, "OPEN_REQUEST_CONFLICT")
        with world.db.sessions() as session:
            assert (
                key_row(session, world, "actual-constraint", food_requests.CREATE)
                is None
            )
    else:
        second = created(world, "second", body=payload(world.alternate))
        assert_error(
            patch(world, second.headers["Location"], {"location_id": world.loc}),
            409,
            "OPEN_REQUEST_CONFLICT",
        )
        with world.db.sessions() as session:
            assert (
                session.get(FoodRequest, second.json()["id"]).location_id
                == world.alternate
            )
            assert len(audit(session, second.json()["id"])) == 1
    with world.db.sessions() as session:
        assert session.get(FoodRequest, first.json()["id"]).open_slot == 1


def test_unrelated_mysql_duplicate_uses_dependency_error(world):
    target = created(world).json()["id"]

    def duplicate_primary_key(_mapper, _connection, row):
        row.id = target

    event.listen(FoodRequest, "before_insert", duplicate_primary_key)
    try:
        assert_error(
            post(world, "duplicate-primary-key", body=payload(world.alternate)),
            503,
            "DEPENDENCY_UNAVAILABLE",
        )
    finally:
        event.remove(FoodRequest, "before_insert", duplicate_primary_key)
    assert created(world, "duplicate-primary-key", body=payload(world.alternate))


@pytest.mark.parametrize("corruption", ["reference", "metadata", "timestamp", "entity"])
def test_corrupt_audit_receipts_fail_safely(world, corruption):
    created(world)
    with world.db.sessions.begin() as session:
        saved = key_row(session, world, "create", food_requests.CREATE)
        evt = session.get(AuditLog, saved.safe_result_reference)
        if corruption == "reference":
            saved.safe_result_reference = str(uuid4())
        elif corruption == "metadata":
            evt.sanitized_metadata = {"organisation_id": world.own}
        elif corruption == "timestamp":
            evt.created_at += timedelta(microseconds=1)
        else:
            evt.entity_id = str(uuid4())
    assert_error(post(world), 503, "DEPENDENCY_UNAVAILABLE")


def test_key_namespaces_and_exact_expiry_boundary(world):
    key = "same-key"
    with world.db.sessions.begin() as session:
        for operation in ("donation.create", "donation.cancel", VERIFICATION_OPERATION):
            session.add(
                IdempotencyKey(
                    user_id=world.actors["owner"],
                    operation=operation,
                    key=sha256(key.encode("ascii")).digest(),
                    request_digest=bytes(32),
                    safe_result_reference=str(uuid4()),
                    expires_at=(NOW + timedelta(days=2)).replace(tzinfo=None),
                )
            )
    first = created(world, key)
    url = first.headers["Location"]
    assert cancel(world, url, key).status_code == 200
    replacement = created(world, "replacement", body=payload(world.alternate))
    assert_error(
        cancel(world, replacement.headers["Location"], key), 409, "IDEMPOTENCY_CONFLICT"
    )
    world.clock[0] += timedelta(days=1) - timedelta(microseconds=1)
    assert_replay(first, post(world, key))
    world.clock[0] += timedelta(microseconds=1)
    fresh = created(world, key)
    assert fresh.json()["id"] != first.json()["id"]
    assert fresh.headers["Idempotency-Replayed"] == "false"
    assert_error(cancel(world, url, key), 409, "REQUEST_STATE_CONFLICT")


def race(*operations):
    gate = Barrier(len(operations), timeout=5)

    def execute(operation):
        gate.wait()
        try:
            return operation()
        except AuthError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        futures = [pool.submit(execute, operation) for operation in operations]
        return [future.result(timeout=10) for future in futures]


def service_create(world, location, key, actor="owner"):
    return world.service.create(
        world.actors[actor], key, FoodRequestCreate.model_validate(payload(location))
    )


@pytest.mark.parametrize("case", ["competing", "identical", "independent"])
def test_concurrent_creates(world, case):
    same_key = case == "identical"
    options = (
        world.alternate if case == "independent" else world.loc,
        "race" if same_key else "another",
        "owner" if same_key else "peer",
    )
    results = race(
        lambda: service_create(world, world.loc, "race"),
        lambda: service_create(world, *options),
    )
    successes = [result for result in results if isinstance(result, tuple)]
    if case == "competing":
        assert len(successes) == 1 and "OPEN_REQUEST_CONFLICT" in results
    elif same_key:
        assert len(successes) == 2 and successes[0][0] == successes[1][0]
        assert {item[1] for item in successes} == {True, False}
    else:
        assert len(successes) == 2 and successes[0][0].id != successes[1][0].id
    with world.db.sessions() as session:
        rows = session.scalars(
            select(FoodRequest).where(FoodRequest.recipient_org_id == world.own)
        ).all()
        assert len(rows) == (2 if case == "independent" else 1)
        assert all(
            row.open_slot == 1 and len(audit(session, row.id)) == 1 for row in rows
        )
        keys = session.scalars(
            select(IdempotencyKey).where(
                IdempotencyKey.user_id.in_(
                    [world.actors["owner"], world.actors["peer"]]
                ),
                IdempotencyKey.operation == food_requests.CREATE,
            )
        ).all()
        assert len(keys) == len(rows)


def test_create_versus_cancel_same_slot(world):
    first = created(world)
    target = UUID(first.json()["id"])
    stopped, attempt = race(
        lambda: world.service.cancel(world.actors["owner"], target, "stop"),
        lambda: service_create(world, world.loc, "new", "peer"),
    )
    assert stopped[0].lifecycle == "CANCELLED"
    assert attempt == "OPEN_REQUEST_CONFLICT" or attempt[0].id != target
    with world.db.sessions() as session:
        assert session.get(FoodRequest, str(target)).open_slot is None
        active = session.scalars(
            select(FoodRequest).where(
                FoodRequest.location_id == world.loc, FoodRequest.open_slot == 1
            )
        ).all()
        assert len(active) == (0 if attempt == "OPEN_REQUEST_CONFLICT" else 1)


def test_competing_moves_to_free_location(world):
    first = created(world)
    second = created(world, "second", body=payload(world.alternate))
    values = FoodRequestPatch(location_id=world.third)
    left, right = race(
        lambda: world.service.update(
            world.actors["owner"], UUID(first.json()["id"]), values
        ),
        lambda: world.service.update(
            world.actors["peer"], UUID(second.json()["id"]), values
        ),
    )
    assert (left == "OPEN_REQUEST_CONFLICT") != (right == "OPEN_REQUEST_CONFLICT")
    with world.db.sessions() as session:
        for result, receipt, original in (
            (left, first, world.loc),
            (right, second, world.alternate),
        ):
            row = session.get(FoodRequest, receipt.json()["id"])
            assert row.location_id == (
                original if result == "OPEN_REQUEST_CONFLICT" else world.third
            )
            assert row.open_slot == 1
            assert len(audit(session, row.id)) == (
                1 if result == "OPEN_REQUEST_CONFLICT" else 2
            )


@pytest.mark.parametrize("same_field", [False, True])
def test_locked_patch_merge_and_same_field_order(world, same_field):
    target = UUID(created(world).json()["id"])
    observed_capacities = []

    def record_capacity(_connection, _cursor, sql, params, _context, _many):
        if sql.startswith("UPDATE food_requests") and "capacity_servings" in params:
            observed_capacities.append(params["capacity_servings"])

    event.listen(world.db.engine, "after_cursor_execute", record_capacity)
    try:
        left, right = race(
            lambda: world.service.update(
                world.actors["owner"], target, FoodRequestPatch(capacity_servings=8)
            ),
            lambda: world.service.update(
                world.actors["peer"],
                target,
                (
                    FoodRequestPatch(capacity_servings=10)
                    if same_field
                    else FoodRequestPatch(urgency="LOW")
                ),
            ),
        )
    finally:
        event.remove(world.db.engine, "after_cursor_execute", record_capacity)
    final = world.service.get(world.actors["owner"], target)
    if same_field:
        assert left.capacity_servings == 8 and right.capacity_servings == 10
        assert sorted(observed_capacities) == [8, 10]
        assert final.capacity_servings == observed_capacities[-1]
    else:
        assert (final.capacity_servings, final.urgency) == (8, "LOW")
    with world.db.sessions() as session:
        assert len(audit(session, str(target))) == 3


def test_patch_versus_cancel(world):
    target = UUID(created(world).json()["id"])
    change, stopped = race(
        lambda: world.service.update(
            world.actors["owner"], target, FoodRequestPatch(capacity_servings=8)
        ),
        lambda: world.service.cancel(world.actors["peer"], target, "stop"),
    )
    assert stopped[0].lifecycle == "CANCELLED"
    row = world.service.get(world.actors["owner"], target)
    assert row.lifecycle == "CANCELLED"
    assert row.capacity_servings == (12 if change == "REQUEST_STATE_CONFLICT" else 8)


def test_suspension_wins_when_mutation_waits_for_organisation(world):
    reached = Event()
    locked = Event()
    proceed = Event()
    engine = world.db.engine

    def changing_status(_connection, _cursor, sql, _params, _context, _many):
        if "suspension" in current_thread().name and sql.lstrip().startswith(
            "UPDATE organisations"
        ):
            locked.set()
            assert proceed.wait(2)
        if (
            "request-mutation" in current_thread().name
            and "FROM organisations" in sql
            and "FOR UPDATE" in sql
        ):
            reached.set()

    event.listen(engine, "before_cursor_execute", changing_status)
    try:
        # Run the actual verification service in the named worker so the SQL
        # hook can pause its update with the organisation lock still held.
        def verify():
            return OrganisationService(world.db).verify(
                world.actors["admin"],
                UUID(world.own),
                "suspend",
                VerificationRequest(
                    action="SUSPEND",
                    expected_status="VERIFIED",
                    expected_version=0,
                    reason="POLICY_CONCERN",
                ),
            )

        with (
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="suspension"
            ) as suspender,
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="request-mutation"
            ) as writer,
        ):
            ending = suspender.submit(verify)
            try:
                assert locked.wait(2)
                attempt = writer.submit(service_create, world, world.loc, "blocked")
                assert reached.wait(2)
            finally:
                proceed.set()
            ending.result(timeout=5)
            with pytest.raises(AuthError, match="verified") as result:
                attempt.result(timeout=5)
            assert result.value.code == "ORGANISATION_STATE_CONFLICT"
    finally:
        event.remove(engine, "before_cursor_execute", changing_status)


@pytest.mark.parametrize("destination_first", [False, True])
def test_create_replay_expires_while_waiting_on_moved_location(
    world, destination_first
):
    lower, higher = sorted([world.loc, world.alternate])
    origin, destination = (higher, lower) if destination_first else (lower, higher)
    first = created(world, body=payload(origin))
    assert (
        patch(
            world, first.headers["Location"], {"location_id": destination}
        ).status_code
        == 200
    )
    entered = Event()
    engine = world.db.engine
    location_order = []

    def location_probe(_connection, _cursor, sql, params, _context, _many):
        if (
            "replay-worker" in current_thread().name
            and "FROM locations" in sql
            and "FOR UPDATE" in sql
        ):
            lock_id = next(
                value for value in params.values() if value in {origin, destination}
            )
            location_order.append(lock_id)
            if lock_id == destination:
                entered.set()

    world.clock[0] = NOW + timedelta(days=1) - timedelta(microseconds=1)
    event.listen(engine, "before_cursor_execute", location_probe)
    try:
        with ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="replay-worker"
        ) as pool:
            with world.db.sessions.begin() as blocker:
                blocker.get(Location, destination, with_for_update=True)
                attempt = pool.submit(service_create, world, origin, "create")
                assert entered.wait(2)
                world.clock[0] += timedelta(microseconds=1)
            receipt, replayed = attempt.result(timeout=5)
        assert not replayed and str(receipt.id) != first.json()["id"]
        assert world.service.get(world.actors["owner"], receipt.id).location_id == UUID(
            origin
        )
        assert location_order == [lower, higher]
    finally:
        event.remove(engine, "before_cursor_execute", location_probe)


def test_list_count_and_page_share_snapshot_under_concurrent_insert(world):
    created(world)
    counted = Event()
    written = Event()
    engine = world.db.engine

    def wait_for_writer(_connection, _cursor, sql, _params, _context, _many):
        if "count(" in sql.lower() and "FROM food_requests" in sql:
            counted.set()
            assert written.wait(2)

    def insert_after_count():
        try:
            assert counted.wait(2)
            service_create(world, world.alternate, "during-list", "peer")
        finally:
            written.set()

    event.listen(engine, "after_cursor_execute", wait_for_writer)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(insert_after_count)
            old_page = world.service.list(world.actors["owner"], FoodRequestFilters())
            writer.result(timeout=5)
    finally:
        event.remove(engine, "after_cursor_execute", wait_for_writer)
    assert old_page.total == len(old_page.items) == 1
    new_page = world.service.list(world.actors["owner"], FoodRequestFilters())
    assert new_page.total == len(new_page.items) == 2
