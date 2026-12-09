from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api.v1.auth import handle_auth_error
from app.api.v1.donations import get_donations
from app.api.v1.donations import router as donations_router
from app.api.v1.reservations import get_reservations, router
from app.core.auth_security import AuthError, sign_access
from app.core.config import AuthSettings
from app.models import (
    AuditLog,
    Donation,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
    Reservation,
    User,
)
from app.schemas.donations import DonationPatch, SyntheticDonationCreate
from app.schemas.organisations import LocationPatch, VerificationRequest
from app.services.auth import AuthService
from app.services.donations import DonationService
from app.services.organisations import OrganisationService
from app.services.reservation_expiry import EXPIRY_BATCH_SIZE, sweep_expired
from app.services.reservations import ReservationService

pytestmark = pytest.mark.mysql
PATH = "/api/v1/reservations"
NOW = datetime(2035, 1, 1, 12, tzinfo=UTC)
DEADLINE = NOW + timedelta(days=3)


@pytest.fixture
def world(auth_database, configured_auth_secret):
    db = auth_database
    time = [NOW]
    settings = AuthSettings()
    svc = ReservationService(db, clock=lambda: time[0], demo_mode=True)
    donations = DonationService(db, clock=lambda: time[0], demo_mode=True)
    orgs = OrganisationService(db)
    app = FastAPI()
    app.state.auth = AuthService(db, settings)
    app.add_exception_handler(AuthError, handle_auth_error)
    app.include_router(donations_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_reservations] = lambda: svc
    app.dependency_overrides[get_donations] = lambda: donations
    with db.sessions.begin() as session:
        organisations = {}
        for name in ("donor", "other_donor", "recipient", "other_recipient"):
            kind = "DONOR" if "donor" in name else "RECIPIENT"
            org = Organisation(
                name=f"Synthetic {name}", type=kind, verification_status="VERIFIED"
            )
            session.add(org)
            session.flush()
            organisations[name] = org.id
        actors = {}
        for name, org_key, role, member_role in (
            ("donor", "donor", "DONOR", "OWNER"),
            ("other_donor", "other_donor", "DONOR", "OWNER"),
            ("recipient", "recipient", "RECIPIENT", "OWNER"),
            ("second_owner", "recipient", "RECIPIENT", "OWNER"),
            ("member", "recipient", "RECIPIENT", "MEMBER"),
            ("other_recipient", "other_recipient", "RECIPIENT", "OWNER"),
            ("admin", None, "ADMIN", None),
        ):
            actor = User(
                email_normalized=f"{uuid4()}@example.invalid",
                display_name="Synthetic actor",
                role=role,
                password_hash="fixture-only",
            )
            session.add(actor)
            session.flush()
            actors[name] = actor.id
            if org_key:
                session.add(
                    OrganisationMember(
                        user_id=actor.id,
                        organisation_id=organisations[org_key],
                        membership_role=member_role,
                    )
                )
        location = Location(
            organisation_id=organisations["donor"],
            label="Fictional library",
            address_private="Private fictional entrance",
            latitude=0,
            longitude=0,
        )
        session.add(location)
        session.flush()
        location_id = location.id

    def headers(actor="recipient", key=None):
        now = datetime.now(UTC)
        result = {
            "Authorization": "Bearer "
            + sign_access(settings, actors[actor], now, now + timedelta(minutes=5))
        }
        return result | ({"Idempotency-Key": key} if key else {})

    def publish(servings=10):
        receipt, _ = donations.create(
            actors["donor"],
            uuid4().hex,
            SyntheticDonationCreate(
                location_id=location_id,
                food_name="Fictional stew",
                category="COOKED_VEG",
                total_servings=servings,
                collection_deadline=DEADLINE,
            ),
        )
        return receipt.id

    try:
        with TestClient(app) as client:
            yield SimpleNamespace(
                db=db,
                client=client,
                headers=headers,
                publish=publish,
                service=svc,
                donations=donations,
                actors=actors,
                organisations=organisations,
                time=time,
                orgs=orgs,
                location=location_id,
            )
    finally:
        with db.sessions.begin() as session:
            listings = select(Donation.id).where(
                Donation.donor_org_id == organisations["donor"]
            )
            reservation_ids = select(Reservation.id).where(
                Reservation.donation_id.in_(listings)
            )
            session.execute(
                delete(AuditLog).where(AuditLog.actor_user_id.in_(actors.values()))
            )
            session.execute(
                delete(AuditLog).where(
                    AuditLog.entity_type == "reservation",
                    AuditLog.entity_id.in_(reservation_ids),
                )
            )
            session.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.user_id.in_(actors.values())
                )
            )
            session.execute(
                delete(Reservation).where(Reservation.donation_id.in_(listings))
            )
            session.execute(
                delete(Donation).where(Donation.donor_org_id == organisations["donor"])
            )
            session.execute(delete(Location).where(Location.id == location_id))
            session.execute(
                delete(OrganisationMember).where(
                    OrganisationMember.user_id.in_(actors.values())
                )
            )
            session.execute(
                delete(Organisation).where(Organisation.id.in_(organisations.values()))
            )
            session.execute(delete(User).where(User.id.in_(actors.values())))


def post(world, donation, servings, key="reserve", actor="recipient"):
    return world.client.post(
        PATH,
        headers=world.headers(actor, key),
        json={"donation_id": str(donation), "servings": servings},
    )


def cancel(world, pickup, key="cancel", actor="recipient"):
    return world.client.post(
        f"{PATH}/{pickup}/cancel", headers=world.headers(actor, key), json={}
    )


def check_balance(world, donation, reserved, available):
    with world.db.sessions() as session:
        row = session.get(Donation, str(donation))
        active = session.scalars(
            select(Reservation).where(
                Reservation.donation_id == str(donation), Reservation.status == "ACTIVE"
            )
        ).all()
        assert (
            row.reserved_servings
            == sum(reservation.servings for reservation in active)
            == reserved
        )
        assert row.total_servings - reserved - row.completed_servings == available
        return [
            (reservation.status, reservation.servings)
            for reservation in session.scalars(
                select(Reservation).where(Reservation.donation_id == str(donation))
            )
        ]


def race(first, second):
    barrier = Barrier(2, timeout=5)

    def start(operation):
        barrier.wait()
        return operation()

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(start, operation) for operation in (first, second)]
        return [result.result(timeout=15) for result in pending]


def test_reserve_partial_cancel_replay_and_freeze(world):
    donation = world.publish()
    assert post(world, donation, True).status_code == 422
    first = post(world, donation, 3)
    assert first.status_code == 201, first.text
    assert first.headers["Idempotency-Replayed"] == "false"
    assert first.headers["Cache-Control"] == "no-store"
    receipt = first.json()
    pickup = receipt["id"]
    assert set(receipt) == {"id", "lifecycle", "created_at"}
    assert post(world, donation, 4).json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert (
        post(world, donation, 1, "duplicate").json()["error"]["code"]
        == "ACTIVE_RESERVATION_CONFLICT"
    )
    assert world.client.get(
        f"/api/v1/donations/discovery/{donation}", headers=world.headers()
    ).json()["has_active_reservation"]
    world.orgs.update_location(
        world.actors["donor"],
        UUID(world.location),
        LocationPatch(address_private="Different entrance"),
    )
    other = post(world, donation, 7, actor="other_recipient")
    assert other.status_code == 201, other.text
    check_balance(world, donation, 10, 0)
    for item, reader in ((pickup, "member"), (other.json()["id"], "other_recipient")):
        detail = world.client.get(
            f"{PATH}/{item}", headers=world.headers(reader)
        ).json()
        assert detail["pickup"] == {
            "label": "Fictional library",
            "address": "Private fictional entrance",
        }
    assert (
        world.client.get(
            f"{PATH}/{pickup}", headers=world.headers("other_recipient")
        ).status_code
        == 404
    )
    assert cancel(world, pickup, actor="member").status_code == 403
    assert cancel(world, pickup, actor="donor").status_code == 403
    with pytest.raises(AuthError, match="reserved or completed"):
        world.donations.cancel(world.actors["donor"], donation, "donor-cancel")
    cancelled = cancel(world, pickup)
    assert cancelled.status_code == 200, cancelled.text
    repeat = cancel(world, pickup)
    assert (
        repeat.headers["Idempotency-Replayed"] == "true"
        and repeat.json() == cancelled.json()
    )
    world.time[0] = NOW + timedelta(days=2)
    delayed = post(world, donation, 3)
    assert (
        delayed.headers["Idempotency-Replayed"] == "true" and delayed.json() == receipt
    )
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )
    history = world.client.get(f"{PATH}?view=history", headers=world.headers()).json()[
        "items"
    ]
    assert (
        len(history) == 1
        and history[0]["status"] == "CANCELLED"
        and "pickup" not in history[0]
    )
    assert cancel(world, other.json()["id"], actor="other_recipient").status_code == 200
    check_balance(world, donation, 0, 10)
    with pytest.raises(AuthError, match="current state"):
        world.donations.update(
            world.actors["donor"], donation, DonationPatch(food_name="Changed")
        )
    assert world.donations.get(world.actors["donor"], donation).has_reservation_history
    donor_history = f"/api/v1/donations/{donation}/reservations?view=history"
    assert (
        world.client.get(
            donor_history, headers=world.headers("other_donor")
        ).status_code
        == 404
    )
    assert (
        world.client.get(donor_history, headers=world.headers("donor")).json()["total"]
        == 2
    )
    assert (
        world.donations.cancel(world.actors["donor"], donation, "donor-cancel")[
            0
        ].lifecycle
        == "CANCELLED"
    )


@pytest.mark.parametrize("same_organisation", [False, True])
def test_competing_recipients_and_final_servings(world, same_organisation):
    donation = world.publish(3)
    other = "second_owner" if same_organisation else "other_recipient"
    results = race(
        lambda: post(world, donation, 3, "first"),
        lambda: post(world, donation, 3, "second", other),
    )
    assert sorted(result.status_code for result in results) == [201, 409]
    loser = next(result for result in results if result.status_code == 409)
    assert loser.json()["error"]["code"] == (
        "ACTIVE_RESERVATION_CONFLICT"
        if same_organisation
        else "RESERVATION_QUANTITY_CONFLICT"
    )
    assert check_balance(world, donation, 3, 0) == [("ACTIVE", 3)]


def test_simultaneous_identical_retries_commit_one_receipt(world):
    donation = world.publish()
    first, second = race(
        lambda: post(world, donation, 4), lambda: post(world, donation, 4)
    )
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert {
        response.headers["Idempotency-Replayed"] for response in (first, second)
    } == {"true", "false"}
    assert check_balance(world, donation, 4, 6) == [("ACTIVE", 4)]


def suspend(world, role):
    return world.orgs.verify(
        world.actors["admin"],
        UUID(world.organisations[role]),
        uuid4().hex,
        VerificationRequest(
            action="SUSPEND",
            expected_status="VERIFIED",
            expected_version=0,
            reason="POLICY_CONCERN",
        ),
    )


@pytest.mark.parametrize("role", ["donor", "recipient"])
def test_suspension_hides_details_and_expiry_releases(world, role):
    donation = world.publish()
    pickup = post(world, donation, 4).json()["id"]
    other_donation = world.publish()
    other_pickup = post(world, other_donation, 2, "second").json()["id"]
    suspend(world, role)
    assert post(world, donation, 4).status_code == (404 if role == "donor" else 409)
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )
    assert cancel(world, pickup).status_code == (200 if role == "donor" else 409)
    world.time[0] = DEADLINE
    for _ in range(1 if role == "donor" else 2):
        assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 1
    assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 0
    check_balance(world, donation, 0, 10)
    assert check_balance(world, other_donation, 0, 10) == [("EXPIRED", 2)]
    expired = world.client.get(f"{PATH}/{other_pickup}", headers=world.headers()).json()
    assert expired["status"] == "EXPIRED" and expired["pickup"] is None


def test_expiry_race_and_logical_deadline_before_cleanup(world):
    donation = world.publish()
    pickup = post(world, donation, 4).json()["id"]
    world.time[0] = DEADLINE
    at_deadline = world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()
    assert at_deadline["status"] == "EXPIRED" and at_deadline["pickup"] is None
    assert world.donations.get(world.actors["donor"], donation).reserved_servings == 0
    assert check_balance(world, donation, 4, 6) == [("ACTIVE", 4)]
    early = ReservationService(
        world.db, clock=lambda: DEADLINE - timedelta(microseconds=1), demo_mode=True
    )

    def attempt_cancel():
        try:
            early.cancel(world.actors["recipient"], UUID(pickup), "race")
        except AuthError as error:
            assert error.code == "RESERVATION_STATE_CONFLICT"
            return "EXPIRED"
        return "CANCELLED"

    status, released = race(
        attempt_cancel, lambda: sweep_expired(world.db, DEADLINE.replace(tzinfo=None))
    )
    assert released == int(status == "EXPIRED")
    assert check_balance(world, donation, 0, 10) == [(status, 4)]
    assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 0
    with world.db.sessions() as session:
        actions = list(
            session.scalars(select(AuditLog.action).where(AuditLog.entity_id == pickup))
        )
        assert sorted(actions) == sorted(
            ["RESERVATION_CREATED", f"RESERVATION_{status}"]
        )


def test_donation_edit_and_verification_share_reservation_lock_order(world):
    donation = world.publish()

    def edit():
        try:
            world.donations.update(
                world.actors["donor"], donation, DonationPatch(total_servings=7)
            )
        except AuthError as error:
            assert error.code == "DONATION_QUANTITY_CONFLICT"

    result, _ = race(lambda: post(world, donation, 6), edit)
    assert result.status_code == 201, result.text
    second = world.publish()
    concurrent, _ = race(
        lambda: post(world, second, 2, "second"), lambda: suspend(world, "donor")
    )
    assert concurrent.status_code in {201, 404}
    if concurrent.status_code == 201:
        detail = world.client.get(
            f"{PATH}/{concurrent.json()['id']}", headers=world.headers()
        ).json()
        assert detail["pickup"] is None


def test_expiry_limits_one_transaction_and_projects_pending_rows(world):
    count = EXPIRY_BATCH_SIZE + 1
    donation = world.publish(count)
    pickup = post(world, donation, 1).json()["id"]
    with world.db.sessions.begin() as session:
        for index in range(count - 1):
            org = Organisation(
                name="Synthetic expiry fixture",
                type="RECIPIENT",
                verification_status="SUSPENDED",
            )
            session.add(org)
            session.flush()
            world.organisations[f"expiry-{index}"] = org.id
            session.add(
                Reservation(
                    donation_id=str(donation),
                    recipient_org_id=org.id,
                    servings=1,
                    status="ACTIVE",
                    expires_at=DEADLINE.replace(tzinfo=None),
                    created_at=NOW.replace(tzinfo=None),
                )
            )
        session.get(
            Donation, str(donation), with_for_update=True
        ).reserved_servings = count
    world.time[0] = DEADLINE
    url = f"/api/v1/donations/{donation}/reservations"
    upcoming = world.client.get(url, headers=world.headers("donor")).json()
    assert upcoming["total"] == 0
    check_balance(world, donation, 1, count - 1)
    history = world.client.get(
        f"{url}?view=history", headers=world.headers("donor")
    ).json()
    assert history["total"] == count and all(
        item["status"] == "EXPIRED" for item in history["items"]
    )
    check_balance(world, donation, 0, count)
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )
