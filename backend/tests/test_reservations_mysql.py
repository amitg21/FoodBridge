from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import delete, select

from app.api.v1.auth import handle_auth_error
from app.api.v1.donations import get_donations
from app.api.v1.donations import router as donations_router
from app.api.v1.reservations import get_reservation_otp, get_reservations, router
from app.core.auth_security import AuthError, sign_access
from app.core.config import AuthSettings
from app.models import (
    AuditLog,
    Donation,
    IdempotencyKey,
    Location,
    Organisation,
    OrganisationMember,
    OrganisationPrimaryLocation,
    PickupGeoSnapshot,
    Reservation,
    ReservationOtpAttempt,
    ReservationOtpIssuance,
    User,
)
from app.schemas.donations import DonationPatch, SyntheticDonationCreate
from app.schemas.organisations import (
    LocationPatch,
    VerificationRequest,
    VerificationSubmission,
)
from app.schemas.reservation_otp import ReservationOtpIssued
from app.services.auth import AuthService
from app.services.donations import DonationService
from app.services.organisations import OrganisationService
from app.services.reservation_expiry import EXPIRY_BATCH_SIZE, sweep_expired
from app.services.reservation_otp import ReservationOtpService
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

    def otp():
        return ReservationOtpService(
            db, bytes(range(32)), clock=lambda: time[0], demo_mode=True
        )

    donations = DonationService(db, clock=lambda: time[0], demo_mode=True)
    orgs = OrganisationService(db)
    app = FastAPI()
    app.state.auth = AuthService(db, settings)
    app.add_exception_handler(AuthError, handle_auth_error)
    app.include_router(donations_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_reservations] = lambda: svc
    app.dependency_overrides[get_reservation_otp] = otp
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
                otp=otp,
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
                delete(ReservationOtpAttempt).where(
                    ReservationOtpAttempt.reservation_id.in_(reservation_ids)
                )
            )
            session.execute(
                delete(ReservationOtpIssuance).where(
                    ReservationOtpIssuance.reservation_id.in_(reservation_ids)
                )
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
                delete(PickupGeoSnapshot).where(
                    PickupGeoSnapshot.donation_id.in_(listings)
                )
            )
            session.execute(
                delete(Donation).where(Donation.donor_org_id == organisations["donor"])
            )
            session.execute(
                delete(OrganisationPrimaryLocation).where(
                    OrganisationPrimaryLocation.organisation_id.in_(
                        organisations.values()
                    )
                )
            )
            session.execute(
                delete(Location).where(
                    Location.organisation_id.in_(organisations.values())
                )
            )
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


def safe_otp_error(response):
    try:
        code = response.json()["error"]["code"]
    except ValueError, KeyError, TypeError:
        return "missing error code"
    if isinstance(code, str) and code in {
        "DEPENDENCY_UNAVAILABLE",
        "FORBIDDEN",
        "IDEMPOTENCY_CONFLICT",
        "INVALID_CREDENTIALS",
        "INVALID_INPUT",
        "NOT_FOUND",
        "ORGANISATION_STATE_CONFLICT",
        "OTP_ATTEMPT_LIMIT",
        "OTP_EXPIRED",
        "OTP_INVALID",
        "OTP_ISSUE_LIMIT",
        "OTP_STALE",
        "RATE_LIMITED",
        "RESERVATION_STATE_CONFLICT",
    }:
        return code
    return "unrecognised error code"


def issue_code(world, pickup, key=None, expected=None, actor="donor", *, status=200):
    response = world.client.post(
        f"{PATH}/{pickup}/otp/issue",
        headers=world.headers(actor, uuid4().hex if key is None else key),
        json={"expected_issuance_id": expected},
    )
    if response.status_code != status:
        pytest.fail(
            f"OTP issuance expected HTTP {status}, received HTTP {response.status_code}"
            f" ({safe_otp_error(response)}).",
            pytrace=False,
        )
    if status == 200:
        try:
            receipt = ReservationOtpIssued.model_validate_json(response.content)
        except ValidationError:
            receipt = None
        if receipt is None:
            pytest.fail("Malformed OTP issuance success response.", pytrace=False)
        replayed = response.headers.get("Idempotency-Replayed")
        if str(receipt.id) != str(pickup) or replayed not in {"true", "false"}:
            pytest.fail("Unexpected OTP receipt scope or replay header.", pytrace=False)
        if (receipt.code is None) != (replayed == "true"):
            pytest.fail("Unexpected code presence in OTP receipt.", pytrace=False)
    return response


def verify_code(world, pickup, issued, key="verify", code=None, actor="recipient"):
    if not issued.get("issuance_id") or (code is None and issued.get("code") is None):
        pytest.fail(
            "OTP verification requires a usable issuance receipt.", pytrace=False
        )
    return world.client.post(
        f"{PATH}/{pickup}/otp/verify",
        headers=world.headers(actor, key),
        json={
            "issuance_id": issued["issuance_id"],
            "code": issued["code"] if code is None else code,
        },
    )


def otp_status(world, pickup, actor="recipient"):
    return world.client.get(f"{PATH}/{pickup}/otp", headers=world.headers(actor))


def donor_donations(world, params, actor="donor"):
    response = world.client.get(
        "/api/v1/donations", params=params, headers=world.headers(actor)
    )
    assert response.status_code == 200
    return response.json()


def test_handover_completes_full_split_exactly_once_and_keeps_scoped_history(
    world, monkeypatch
):
    monkeypatch.setattr("app.services.reservation_otp.randbelow", lambda _: 73)
    donation = world.publish()
    pickup = post(world, donation, 3).json()["id"]
    other = post(world, donation, 7, actor="other_recipient").json()["id"]
    active = donor_donations(world, {"view": "active"})["items"]
    assert [
        (item["id"], item["reserved_servings"], item["available_servings"])
        for item in active
    ] == [(str(donation), 10, 0)]
    first_issue_key = uuid4().hex
    issued = issue_code(world, pickup, key=first_issue_key)
    assert issued.status_code == 200
    assert issued.headers["cache-control"] == "no-store"
    if issued.json()["code"] != "000073":
        pytest.fail(
            "OTP issuance did not preserve the expected zero padding.", pytrace=False
        )
    replayed_issue = issue_code(world, pickup, key=first_issue_key)
    assert replayed_issue.headers["Idempotency-Replayed"] == "true"
    assert "code" not in otp_status(world, pickup).json()
    completion = verify_code(world, pickup, issued.json())
    assert completion.status_code == 200
    receipt = completion.json()
    assert receipt["lifecycle"] == "COMPLETED"
    assert verify_code(world, pickup, issued.json(), key="new").status_code == 409
    assert (
        verify_code(world, pickup, issued.json(), code="000074").json()["error"]["code"]
        == "IDEMPOTENCY_CONFLICT"
    )
    assert check_balance(world, donation, 7, 0)
    active = donor_donations(world, {"view": "active"})["items"]
    assert [
        (item["id"], item["completed_servings"], item["reserved_servings"])
        for item in active
    ] == [(str(donation), 3, 7)]
    client = world.client
    for path, actor in (
        (PATH, "recipient"),
        (f"/api/v1/donations/{donation}/reservations", "donor"),
    ):
        history = client.get(
            f"{path}?view=history", headers=world.headers(actor)
        ).json()["items"]
        assert [(row["id"], row["status"], row["ended_at"]) for row in history] == [
            (pickup, "COMPLETED", receipt["completed_at"])
        ]
        assert "pickup" not in history[0]
    assert (
        client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"] is None
    )
    assert (
        client.get(
            f"/api/v1/donations/{donation}/reservations/{pickup}",
            headers=world.headers("donor"),
        ).json()["status"]
        == "COMPLETED"
    )
    assert (
        client.get(
            f"/api/v1/donations/{donation}/reservations/{pickup}",
            headers=world.headers("other_donor"),
        ).status_code
        == 404
    )
    conflict = issue_code(world, other, key=first_issue_key, status=409)
    assert safe_otp_error(conflict) == "IDEMPOTENCY_CONFLICT"
    monkeypatch.setattr("app.services.reservation_otp.randbelow", lambda _: 76)
    other_issued = issue_code(world, other)
    assert (
        verify_code(
            world, other, other_issued.json(), actor="other_recipient"
        ).status_code
        == 200
    )
    assert check_balance(world, donation, 0, 0)
    assert donor_donations(world, {"view": "active"})["total"] == 0
    history = donor_donations(world, {"view": "history"})["items"]
    assert [
        (item["id"], item["lifecycle"], item["completed_servings"]) for item in history
    ] == [(str(donation), "OPEN", 10)]
    with world.db.sessions() as session:
        listing = session.get(Donation, str(donation))
        assert (listing.lifecycle, listing.completed_servings) == ("OPEN", 10)
        events = session.scalars(
            select(AuditLog).where(
                AuditLog.entity_id == pickup, AuditLog.action == "RESERVATION_COMPLETED"
            )
        ).all()
        assert len(events) == 1 and set(events[0].sanitized_metadata) == {
            "organisation_id",
            "donation_id",
        }
    # The original receipt replays after code expiry, before its own 24-hour deadline.
    world.time[0] = NOW + timedelta(minutes=6)
    replay = verify_code(world, pickup, issued.json())
    assert replay.json() == receipt and replay.headers["Idempotency-Replayed"] == "true"


def test_donor_views_filter_before_paging_and_keep_the_default_list(world):
    active_older, cancelled, active_newer, expired, closed = [
        world.publish() for _ in range(5)
    ]
    assert (
        world.client.post(
            f"/api/v1/donations/{cancelled}/cancel",
            headers=world.headers("donor", "cancel-listing"),
            json={},
        ).status_code
        == 200
    )
    with world.db.sessions.begin() as session:
        session.get(Donation, str(expired)).collection_deadline = NOW.replace(
            tzinfo=None
        )
        session.get(Donation, str(closed)).lifecycle = "CLOSED"
    expected = {
        "active": {str(active_older), str(active_newer)},
        "history": {str(cancelled), str(expired), str(closed)},
    }
    for view, ids in expected.items():
        seen = []
        for offset in range(len(ids)):
            page = donor_donations(world, {"view": view, "limit": 1, "offset": offset})
            assert (page["total"], page["limit"], page["offset"]) == (
                len(ids),
                1,
                offset,
            )
            seen.append(page["items"][0]["id"])
        assert seen == sorted(ids, reverse=True)
        assert (
            donor_donations(world, {"view": view, "limit": 1, "offset": len(ids)})[
                "items"
            ]
            == []
        )
        assert donor_donations(world, {"view": view}, actor="other_donor")["total"] == 0
    assert donor_donations(world, {})["total"] == 5


def test_attempt_and_issue_budgets_survive_reissues_and_fresh_service_instances(
    world, monkeypatch
):
    generated = iter([1, 1, 2, 3, 4])
    monkeypatch.setattr(
        "app.services.reservation_otp.randbelow", lambda _: next(generated)
    )
    donation = world.publish()
    pickup = post(world, donation, 3).json()["id"]
    first_issue_key = uuid4().hex
    first = issue_code(world, pickup, key=first_issue_key).json()
    for index in range(2):
        assert (
            verify_code(world, pickup, first, key=f"bad{index}", code="999999").json()[
                "error"
            ]["code"]
            == "OTP_INVALID"
        )
    assert (
        verify_code(world, pickup, first, key="bad0", code="999999").status_code == 422
    )
    assert (
        verify_code(world, pickup, first, key="bad0", code="999998").status_code == 409
    )
    assert (
        safe_otp_error(issue_code(world, pickup, key="delayed", status=409))
        == "OTP_STALE"
    )
    second = issue_code(world, pickup, "second", first["issuance_id"]).json()
    if second["code"] != "000002":
        pytest.fail(
            "OTP reissue did not select the expected fresh value.", pytrace=False
        )
    stale_replay = issue_code(world, pickup, key=first_issue_key)
    assert stale_replay.headers["Idempotency-Replayed"] == "true"
    assert (
        verify_code(world, pickup, first, key="superseded").json()["error"]["code"]
        == "OTP_STALE"
    )
    third = issue_code(world, pickup, "third", second["issuance_id"]).json()
    world.time[0] = NOW + timedelta(minutes=1)
    issue_denied = issue_code(world, pickup, "fourth", third["issuance_id"], status=429)
    assert safe_otp_error(issue_denied) == "OTP_ISSUE_LIMIT"
    assert issue_denied.headers["Retry-After"] == "840"
    for index in range(2, 5):
        assert (
            verify_code(
                world, pickup, third, key=f"bad{index}", code="999999"
            ).status_code
            == 422
        )
    assert otp_status(world, pickup).json()["attempt_limit_until"]
    locked = verify_code(world, pickup, third)
    assert locked.status_code == 429 and locked.headers["Retry-After"] == "840"
    world.time[0] = NOW + timedelta(minutes=15)
    assert otp_status(world, pickup).json()["attempt_limit_until"] is None
    newest = issue_code(world, pickup, "newest", third["issuance_id"]).json()
    assert verify_code(world, pickup, newest).status_code == 200
    with world.db.sessions() as session:
        failures = session.scalars(
            select(ReservationOtpAttempt).where(
                ReservationOtpAttempt.reservation_id == pickup,
                ReservationOtpAttempt.outcome == "MISMATCH",
            )
        ).all()
        assert len(failures) == 5


def test_otp_scope_versions_and_deadlines(world):
    donation = world.publish()
    pickup = post(world, donation, 3).json()["id"]
    issue_code(world, pickup, actor="recipient", status=403)
    issue_code(world, pickup, actor="other_donor", status=404)
    assert otp_status(world, pickup, actor="member").status_code == 403
    assert otp_status(world, pickup, actor="other_recipient").status_code == 404
    first = issue_code(world, pickup).json()
    assert verify_code(world, pickup, first, actor="donor").status_code == 403
    assert verify_code(world, pickup, first, actor="other_recipient").status_code == 404
    assert (
        verify_code(world, pickup, first, code="12345").json()["error"]["code"]
        == "INVALID_INPUT"
    )
    with world.db.sessions.begin() as session:
        donor = session.get(Organisation, world.organisations["donor"])
        donor.verification_status = "SUSPENDED"
        donor.verification_version += 1
    assert (
        verify_code(world, pickup, first).json()["error"]["code"]
        == "ORGANISATION_STATE_CONFLICT"
    )
    with world.db.sessions.begin() as session:
        donor = session.get(Organisation, world.organisations["donor"])
        donor.verification_status = "VERIFIED"
        donor.verification_version += 1
    assert otp_status(world, pickup).json()["state"] == "INVALIDATED"
    assert verify_code(world, pickup, first).json()["error"]["code"] == "OTP_STALE"
    second = issue_code(world, pickup, "second", first["issuance_id"]).json()
    world.time[0] = NOW + timedelta(minutes=5)
    assert verify_code(world, pickup, second).json()["error"]["code"] == "OTP_EXPIRED"
    world.time[0] = DEADLINE - timedelta(seconds=1)
    third = issue_code(world, pickup, "third", second["issuance_id"]).json()
    assert datetime.fromisoformat(third["expires_at"]) == DEADLINE
    world.time[0] = DEADLINE
    assert (
        verify_code(world, pickup, third).json()["error"]["code"]
        == "RESERVATION_STATE_CONFLICT"
    )
    assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 1
    assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 0
    assert check_balance(world, donation, 0, 10)


@pytest.mark.parametrize("competitor", ["same_key", "other_owner", "cancel", "expiry"])
def test_handover_races_have_one_terminal_transition(world, competitor):
    donation = world.publish()
    pickup = post(world, donation, 10).json()["id"]
    issued = issue_code(world, pickup).json()
    if competitor == "same_key":
        competing = partial(verify_code, world, pickup, issued)
    elif competitor == "other_owner":
        competing = partial(verify_code, world, pickup, issued, actor="second_owner")
    elif competitor == "cancel":
        competing = partial(cancel, world, pickup)
    else:
        competing = partial(sweep_expired, world.db, DEADLINE.replace(tzinfo=None))
    first, second = race(lambda: verify_code(world, pickup, issued), competing)
    if competitor == "same_key":
        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
        assert {
            first.headers["Idempotency-Replayed"],
            second.headers["Idempotency-Replayed"],
        } == {"false", "true"}
    elif competitor == "expiry":
        assert (first.status_code, second) in {(200, 0), (409, 1)}
    else:
        assert sorted([first.status_code, second.status_code]) == [200, 409]
    with world.db.sessions() as session:
        row = session.get(Reservation, pickup)
        assert row.status in {"COMPLETED", "CANCELLED", "EXPIRED"}
        events = session.scalars(
            select(AuditLog).where(
                AuditLog.entity_id == pickup, AuditLog.action != "RESERVATION_CREATED"
            )
        ).all()
        assert len(events) == 1
        issuance = session.get(ReservationOtpIssuance, issued["issuance_id"])
        assert (issuance.consumed_at is not None) == (row.status == "COMPLETED")
        assert (issuance.invalidated_at is not None) == (row.status != "COMPLETED")
        assert check_balance(world, donation, 0, 0 if row.status == "COMPLETED" else 10)


def test_handover_rolls_back_counter_audit_and_attempt_if_receipt_write_fails(
    world, monkeypatch
):
    from app.services import reservation_otp

    donation = world.publish()
    monkeypatch.setattr("app.services.reservation_otp.randbelow", lambda _: 73)
    pickup = post(world, donation, 10).json()["id"]
    issued = issue_code(world, pickup).json()

    def fail(session, *_arguments, **_options):
        session.flush()
        raise AuthError(503, "DEPENDENCY_UNAVAILABLE", "Fixture failure")

    with monkeypatch.context() as patch:
        patch.setattr(reservation_otp, "remember", fail)
        assert verify_code(world, pickup, issued).status_code == 503
        assert (
            verify_code(world, pickup, issued, code="999999", key="bad").status_code
            == 503
        )
    assert check_balance(world, donation, 10, 0)
    with world.db.sessions() as session:
        assert (
            session.get(ReservationOtpIssuance, issued["issuance_id"]).consumed_at
            is None
        )
        assert (
            session.scalar(
                select(ReservationOtpAttempt.id).where(
                    ReservationOtpAttempt.reservation_id == pickup
                )
            )
            is None
        )
        assert (
            session.scalar(
                select(AuditLog.id).where(
                    AuditLog.entity_id == pickup,
                    AuditLog.action == "RESERVATION_COMPLETED",
                )
            )
            is None
        )
    assert verify_code(world, pickup, issued).status_code == 200


def test_reserve_partial_cancel_replay_and_freeze(world):
    world.orgs.update_location(
        world.actors["donor"],
        UUID(world.location),
        LocationPatch(
            fixture={
                "city_id": "lake-city",
                "area_id": "lake-west",
                "site_id": "lake-west-a",
            }
        ),
    )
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
        f"/api/v1/donations/discovery/{donation}?city_id=lake-city",
        headers=world.headers(),
    ).json()["has_active_reservation"]
    world.orgs.update_location(
        world.actors["donor"],
        UUID(world.location),
        LocationPatch(
            fixture={
                "city_id": "river-city",
                "area_id": "river-north",
                "site_id": "river-north-a",
            }
        ),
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
            "address": "Fictional landing A, West Landing",
        }
        directions = world.client.get(
            f"{PATH}/{item}/directions", headers=world.headers(reader)
        )
        assert directions.headers["Cache-Control"] == "no-store"
        assert directions.json()["destination"] == {
            "latitude": 23.24753,
            "longitude": 77.33859,
        }
    assert (
        world.client.get(
            f"{PATH}/{pickup}/directions", headers=world.headers("other_recipient")
        ).status_code
        == 404
    )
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
def test_active_pickups_block_material_primary_changes(world, role):
    donation = world.publish()
    pickup = post(world, donation, 4).json()["id"]
    legacy = world.client.get(
        f"{PATH}/{pickup}/directions", headers=world.headers()
    ).json()
    assert legacy["destination"] is None
    target = UUID(world.organisations[role])
    data = VerificationSubmission(
        fixture={
            "city_id": "lake-city",
            "area_id": "lake-west",
            "site_id": "lake-west-a",
        },
        label="Synthetic primary",
        expected_verification_version=0,
    )
    with pytest.raises(AuthError) as blocked:
        world.orgs.submit_verification(
            world.actors[role], target, "change-primary", data
        )
    assert blocked.value.code == "PRIMARY_LOCATION_ACTIVE_PICKUPS"
    assert cancel(world, pickup).status_code == 200
    decision, replay = world.orgs.submit_verification(
        world.actors[role], target, "change-primary", data
    )
    assert not replay
    assert (decision.verification_status, decision.verification_version) == (
        "PENDING",
        1,
    )
    assert (
        world.client.get(
            f"{PATH}/{pickup}/directions", headers=world.headers()
        ).status_code
        == 404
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
