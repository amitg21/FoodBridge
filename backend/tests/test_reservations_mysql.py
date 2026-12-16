from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from io import BytesIO
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.api.v1.auth import handle_auth_error
from app.api.v1.donations import get_donations
from app.api.v1.donations import router as donations_router
from app.api.v1.home import get_home
from app.api.v1.home import router as home_router
from app.api.v1.organisations import get_organisations, legacy_locations_router
from app.api.v1.organisations import router as organisations_router
from app.api.v1.reservations import get_reservation_otp, get_reservations, router
from app.core.auth_security import AuthError, sign_access
from app.core.config import AuthSettings
from app.models import (
    AuditLog,
    Donation,
    GeoArea,
    GeoCity,
    GeoFixtureSite,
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
from app.schemas.donations import DonationPatch
from app.schemas.geography import GeographicPageFilters
from app.schemas.organisations import (
    LocationFilters,
    LocationPatch,
    VerificationRequest,
    VerificationSubmission,
)
from app.schemas.reservation_otp import ReservationOtpIssued
from app.services.auth import AuthService
from app.services.donations import DonationService
from app.services.geography_discovery import RecipientDiscovery
from app.services.geography_places import assign_fixture, fixtures
from app.services.home import HomeService
from app.services.organisations import OrganisationService
from app.services.reservation_expiry import EXPIRY_BATCH_SIZE, sweep_expired
from app.services.reservation_otp import ReservationOtpService
from app.services.reservations import ReservationService

pytestmark = pytest.mark.mysql
PATH = "/api/v1/reservations"
HOME_PATH = "/api/v1/users/me/home"
NOW = datetime(2035, 1, 1, 12, tzinfo=UTC)
DEADLINE = NOW + timedelta(days=3)


@pytest.fixture
def world(auth_database, configured_auth_secret):
    db = auth_database
    time = [NOW]
    settings = AuthSettings()
    svc = ReservationService(
        db, clock=lambda: time[0], demo_mode=True, allow_legacy=True
    )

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
    app.include_router(home_router, prefix="/api/v1")
    app.include_router(organisations_router, prefix="/api/v1")
    app.include_router(legacy_locations_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_reservations] = lambda: svc
    app.dependency_overrides[get_reservation_otp] = otp
    app.dependency_overrides[get_donations] = lambda: donations
    app.dependency_overrides[get_organisations] = lambda: orgs
    app.dependency_overrides[get_home] = lambda: HomeService(
        db, clock=lambda: time[0], demo_mode=True
    )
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
        assign_fixture(location, session.get(GeoFixtureSite, "lake-west-a"))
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

    def publish():
        # Seed an existing listing at its historical pickup place.
        with db.sessions.begin() as session:
            stamp = time[0].replace(tzinfo=None)
            donation = Donation(
                donor_org_id=organisations["donor"],
                location_id=location_id,
                listing_kind="SYNTHETIC",
                food_items=[
                    {"name": "Fictional stew", "category": "COOKED_VEG"},
                    {"name": "Rice", "category": None},
                ],
                collection_deadline=DEADLINE.replace(tzinfo=None),
                created_at=stamp,
                updated_at=stamp,
            )
            session.add(donation)
            session.flush()
            return UUID(donation.id)

    cleanup = {"real_catalog": False}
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
                cleanup=cleanup,
            )
    finally:
        with db.sessions.begin() as session:
            owned_sites = session.scalars(
                select(Location.geo_fixture_site_id).where(
                    Location.organisation_id.in_(organisations.values()),
                    Location.geo_fixture_site_id.startswith("pin-"),
                )
            ).all()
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
                delete(GeoFixtureSite).where(GeoFixtureSite.id.in_(owned_sites))
            )
            if cleanup["real_catalog"]:
                session.execute(delete(GeoArea).where(GeoArea.id == "real"))
                session.execute(delete(GeoCity).where(GeoCity.id == "real"))
            session.execute(
                delete(OrganisationMember).where(
                    OrganisationMember.user_id.in_(actors.values())
                )
            )
            session.execute(
                delete(Organisation).where(Organisation.id.in_(organisations.values()))
            )
            session.execute(delete(User).where(User.id.in_(actors.values())))


def post(world, donation, key="reserve", actor="recipient"):
    return world.client.post(
        PATH,
        headers=world.headers(actor, key),
        json={"donation_id": str(donation)},
    )


def cancel(world, pickup, key="cancel", actor="recipient"):
    return world.client.post(
        f"{PATH}/{pickup}/cancel", headers=world.headers(actor, key), json={}
    )


def save_recipient_location(
    world, role="recipient", *, latitude=23.256123, longitude=77.412345, version=0
):
    with world.db.sessions() as session:
        world.cleanup["real_catalog"] |= session.get(GeoCity, "real") is None
    return world.orgs.submit_verification(
        world.actors[role],
        UUID(world.organisations[role]),
        f"recipient-location-{version}",
        VerificationSubmission(
            fixture={"source": "real", "latitude": latitude, "longitude": longitude},
            label="Recipient location",
            expected_verification_version=version,
        ),
    )


def test_donor_posts_photo_and_completes_pickup_without_donor_approval(world):
    with world.db.sessions.begin() as session:
        world.cleanup["real_catalog"] = session.get(GeoCity, "real") is None
        for role in ("donor", "other_recipient"):
            session.get(
                Organisation, world.organisations[role]
            ).verification_status = "PENDING"

    for role in ("donor", "recipient"):
        world.orgs.submit_verification(
            world.actors[role],
            UUID(world.organisations[role]),
            "set-primary",
            VerificationSubmission(
                fixture={
                    "source": "real",
                    "latitude": 23.256123,
                    "longitude": 77.412345,
                },
                label=f"Fictional {role} primary",
                expected_verification_version=0,
            ),
        )
    donor_place = world.orgs.get_primary_location(
        world.actors["donor"], UUID(world.organisations["donor"])
    )
    photo = BytesIO()
    picture = Image.new("RGB", (64, 48), "green")
    exif = picture.getexif()
    exif[270] = "Private test metadata"
    picture.save(photo, format="JPEG", exif=exif)
    body = {
        "location_id": str(donor_place.id),
        "items": [{"name": "Rice"}],
        "collection_deadline": DEADLINE.isoformat(),
        "photo_base64": b64encode(photo.getvalue()).decode("ascii"),
    }
    path = "/api/v1/donations"
    bad = world.client.post(
        path,
        headers=world.headers("donor", "bad"),
        json=body | {"photo_base64": "dGVzdA=="},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "INVALID_DONATION_PHOTO"
    response = world.client.post(
        path, headers=world.headers("donor", "publish"), json=body
    )
    assert response.status_code == 201
    donation = response.json()["id"]
    replay = world.client.post(
        path, headers=world.headers("donor", "publish"), json=body
    )
    assert replay.headers["Idempotency-Replayed"] == "true"
    assert replay.json()["id"] == donation

    query = "city_id=real&radius_km=5"
    feed = world.client.get(
        f"/api/v1/donations/discovery?{query}", headers=world.headers()
    ).json()
    assert all("photo_base64" not in item for item in feed["items"])
    detail = f"/api/v1/donations/discovery/{donation}?{query}"
    found = world.client.get(detail, headers=world.headers())
    assert found.headers["Cache-Control"] == "no-store"
    with Image.open(BytesIO(b64decode(found.json()["photo_base64"]))) as image:
        assert not image.getexif()
    owner_detail = f"/api/v1/donations/{donation}"
    removed = world.client.patch(
        owner_detail, headers=world.headers("donor"), json={"photo_base64": None}
    )
    assert removed.status_code == 200
    assert (
        "photo_base64" not in world.client.get(detail, headers=world.headers()).json()
    )
    replacement = world.client.patch(
        owner_detail,
        headers=world.headers("donor"),
        json={"photo_base64": body["photo_base64"]},
    )
    assert replacement.status_code == 200
    assert world.client.get(detail, headers=world.headers()).json()["photo_base64"]
    assert (
        world.client.get(detail, headers=world.headers("other_recipient")).status_code
        == 403
    )
    assert post(world, donation, actor="other_recipient").status_code == 409
    pickup = post(world, donation).json()["id"]
    removed_after_booking = world.client.patch(
        owner_detail, headers=world.headers("donor"), json={"photo_base64": None}
    )
    assert removed_after_booking.status_code == 200
    assert removed_after_booking.json()["status"] == "RESERVED"
    assert (
        "photo_base64" not in world.client.get(detail, headers=world.headers()).json()
    )
    assert world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()[
        "pickup"
    ]
    assert (
        world.client.get(
            f"{PATH}/{pickup}", headers=world.headers("other_recipient")
        ).status_code
        == 404
    )
    issued = issue_code(world, pickup).json()
    assert verify_code(world, pickup, issued).status_code == 200
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )


def test_primary_location_preview_is_private_and_reads_the_current_pin(world):
    with world.db.sessions() as session:
        world.cleanup["real_catalog"] = session.get(GeoCity, "real") is None
    org_id = world.organisations["recipient"]
    path = f"/api/v1/organisations/{org_id}/primary-location"
    assert world.client.get(path).status_code == 401
    assert world.client.get(path, headers=world.headers()).json() is None

    seen = set()
    for version, label, latitude in (
        (0, "First location", 17.423456),
        (1, "Updated location", 17.425678),
    ):
        pin = {"latitude": latitude, "longitude": 78.456789}
        world.orgs.submit_verification(
            world.actors["recipient"],
            UUID(org_id),
            f"pin-{version}",
            VerificationSubmission(
                fixture={"source": "real", **pin},
                label=label,
                expected_verification_version=version,
            ),
        )
        response = world.client.get(path, headers=world.headers())
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        saved = response.json()
        location_id = saved["id"]
        assert str(UUID(location_id)) not in seen
        seen.add(location_id)
        assert saved == {
            "id": location_id,
            "label": label,
            "point": pin,
            "publish_coarse_area": False,
        }
        assert world.client.get(path, headers=world.headers("member")).json() == saved
        for account in ("other_recipient", "admin"):
            assert (
                world.client.get(path, headers=world.headers(account)).status_code
                == 404
            )


def test_new_donations_use_the_current_primary_and_keep_the_location_at_posting(world):
    with world.db.sessions() as session:
        world.cleanup["real_catalog"] = session.get(GeoCity, "real") is None
    owner = world.actors["donor"]
    organisation_id = UUID(world.organisations["donor"])
    path = "/api/v1/donations/synthetic"
    body = {"items": [{"name": "Rice"}], "collection_deadline": DEADLINE.isoformat()}

    def publish(location_id, key):
        return world.client.post(
            path,
            headers=world.headers("donor", key),
            json=body | {"location_id": str(location_id)},
        )

    def move_pin(latitude, version):
        world.orgs.submit_verification(
            owner,
            organisation_id,
            f"set-primary-{version}",
            VerificationSubmission(
                fixture={
                    "source": "real",
                    "latitude": latitude,
                    "longitude": 77.412345,
                },
                label="Fictional primary location",
                expected_verification_version=version,
            ),
        )
        return world.orgs.get_primary_location(owner, organisation_id)

    assert publish(world.location, "missing").json()["error"]["code"] == (
        "PRIMARY_PICKUP_LOCATION_REQUIRED"
    )
    first = move_pin(23.256123, 0)
    assert publish(world.location, "extra").status_code == 409
    initial = publish(first.id, "original")
    assert initial.status_code == 201, initial.text
    donation_id = initial.json()["id"]
    second = move_pin(23.276123, 1)
    with pytest.raises(AuthError) as immutable:
        world.orgs.update_location(
            owner, first.id, LocationPatch(label="Other entrance")
        )
    assert immutable.value.code == "PICKUP_LOCATION_IMMUTABLE"
    save_recipient_location(world)
    pickup = post(world, donation_id).json()["id"]
    directions = f"{PATH}/{pickup}/directions"
    target = world.client.get(directions, headers=world.headers()).json()
    assert target["destination"] == first.point.model_dump()

    assert publish(first.id, "stale").status_code == 409
    replay = publish(first.id, "original")
    assert replay.headers["Idempotency-Replayed"] == "true"
    assert replay.json() == initial.json()
    updated = publish(second.id, "current")
    assert updated.status_code == 201
    current_path = f"/api/v1/donations/{updated.json()['id']}"
    assert world.client.get(current_path, headers=world.headers("donor")).json()[
        "location_id"
    ] == str(second.id)
    patch = world.client.patch(
        current_path,
        headers=world.headers("donor"),
        json={"location_id": str(first.id)},
    )
    assert patch.status_code == 422
    assert world.client.get(directions, headers=world.headers()).json() == target


def test_phone_sharing_is_opt_in_and_limited_to_the_active_pickup_partner(world):
    donor_contact = f"/api/v1/organisations/{world.organisations['donor']}/contact"
    recipient_contact = (
        f"/api/v1/organisations/{world.organisations['recipient']}/contact"
    )
    donor = world.headers("donor")
    recipient = world.headers("recipient")
    contact = {
        "name": "Private contact",
        "email": "pickup@example.invalid",
        "phone": "+12025550100",
        "share_phone": False,
    }
    assert world.client.get(donor_contact, headers=donor).json()["share_phone"] is False
    assert world.client.get(donor_contact, headers=recipient).status_code == 404
    assert world.client.get(
        donor_contact, headers=world.headers("admin")
    ).status_code in {403, 404}
    assert (
        world.client.patch(
            recipient_contact, headers=world.headers("member"), json=contact
        ).status_code
        == 403
    )
    assert (
        world.client.patch(donor_contact, headers=donor, json=contact).status_code
        == 200
    )
    assert (
        world.client.patch(
            recipient_contact, headers=recipient, json=contact | {"share_phone": True}
        ).status_code
        == 200
    )

    donation = world.publish()
    pickup = post(world, donation).json()["id"]
    recipient_detail = f"{PATH}/{pickup}"
    donor_detail = f"/api/v1/donations/{donation}/reservations/{pickup}"
    response = world.client.get(recipient_detail, headers=recipient)
    assert "pickup_phone" not in response.json()
    assert response.headers["cache-control"] == "no-store"
    assert (
        world.client.get(donor_detail, headers=donor).json()["pickup_phone"]
        == contact["phone"]
    )

    assert (
        world.client.patch(
            donor_contact, headers=donor, json=contact | {"share_phone": True}
        ).status_code
        == 200
    )
    response = world.client.get(recipient_detail, headers=recipient)
    assert response.json()["pickup_phone"] == contact["phone"]
    assert contact["name"] not in response.text
    assert contact["email"] not in response.text
    for path in (PATH, HOME_PATH):
        assert contact["phone"] not in world.client.get(path, headers=recipient).text
    assert (
        world.client.get(
            recipient_detail, headers=world.headers("other_recipient")
        ).status_code
        == 404
    )

    assert (
        world.client.patch(donor_contact, headers=donor, json=contact).status_code
        == 200
    )
    assert (
        "pickup_phone"
        not in world.client.get(recipient_detail, headers=recipient).json()
    )
    assert (
        world.client.patch(
            donor_contact, headers=donor, json=contact | {"share_phone": True}
        ).status_code
        == 200
    )
    assert (
        verify_code(world, pickup, issue_code(world, pickup).json()).status_code == 200
    )
    assert (
        "pickup_phone"
        not in world.client.get(recipient_detail, headers=recipient).json()
    )
    assert "pickup_phone" not in world.client.get(donor_detail, headers=donor).json()


def pickup_states(world, donation):
    with world.db.sessions() as session:
        listing = session.get(Donation, str(donation))
        rows = session.scalars(
            select(Reservation).where(Reservation.donation_id == str(donation))
        ).all()
        slots = sum(row.whole_slot == 1 for row in rows)
        assert listing.total_servings is None
        assert (listing.reserved_servings, listing.completed_servings) == (0, 0)
        assert slots == sum(row.status in {"ACTIVE", "COMPLETED"} for row in rows) <= 1
        assert all(row.servings is None for row in rows)
        assert (listing.lifecycle == "CLOSED") == any(
            row.status == "COMPLETED" for row in rows
        )
        return [row.status for row in rows]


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


def test_handover_completes_entire_donation_exactly_once_and_keeps_scoped_history(
    world, monkeypatch
):
    monkeypatch.setattr("app.services.reservation_otp.randbelow", lambda _: 73)
    donation = world.publish()
    pickup = post(world, donation).json()["id"]
    assert post(world, donation, actor="other_recipient").status_code == 409
    assert home_counts(world, "donor") == (0, 1, 1)
    assert home_counts(world, "recipient") == (0, 1, None)
    assert home_counts(world, "other_recipient") == (0, 0, None)
    active = donor_donations(world, {"view": "active"})["items"]
    assert [(item["id"], item["status"]) for item in active] == [
        (str(donation), "RESERVED")
    ]
    first_issue_key = uuid4().hex
    issued = issue_code(world, pickup, key=first_issue_key)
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
    assert home_counts(world, "donor") == (1, 0, 0)
    assert home_counts(world, "recipient") == (1, 0, None)
    assert home_counts(world, "member") == (1, 0, None)
    assert home_counts(world, "other_recipient") == (0, 0, None)
    assert home_counts(world, "other_donor") == (0, 0, 0)
    assert verify_code(world, pickup, issued.json(), key="new").status_code == 409
    assert (
        verify_code(world, pickup, issued.json(), code="000074").json()["error"]["code"]
        == "IDEMPOTENCY_CONFLICT"
    )
    assert post(world, donation, actor="other_recipient").status_code == 409
    assert pickup_states(world, donation) == ["COMPLETED"]
    for path, actor in (
        (PATH, "recipient"),
        (f"/api/v1/donations/{donation}/reservations", "donor"),
    ):
        history = world.client.get(
            f"{path}?view=history", headers=world.headers(actor)
        ).json()["items"]
        assert [(row["id"], row["status"], row["ended_at"]) for row in history] == [
            (pickup, "COMPLETED", receipt["completed_at"])
        ]
        assert [item["name"] for item in history[0]["items"]] == [
            "Fictional stew",
            "Rice",
        ]
        assert {"pickup", "servings"}.isdisjoint(history[0])
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )
    donor_path = f"/api/v1/donations/{donation}/reservations/{pickup}"
    assert (
        world.client.get(donor_path, headers=world.headers("donor")).json()["status"]
        == "COMPLETED"
    )
    assert (
        world.client.get(donor_path, headers=world.headers("other_donor")).status_code
        == 404
    )
    assert donor_donations(world, {"view": "active"})["total"] == 0
    history = donor_donations(world, {"view": "history"})["items"]
    assert [(row["id"], row["status"]) for row in history] == [
        (str(donation), "COMPLETED")
    ]
    with world.db.sessions() as session:
        events = session.scalars(
            select(AuditLog).where(
                AuditLog.entity_id == pickup, AuditLog.action == "RESERVATION_COMPLETED"
            )
        ).all()
        assert len(events) == 1 and set(events[0].sanitized_metadata) == {
            "organisation_id",
            "donation_id",
        }
    world.time[0] = NOW + timedelta(minutes=6)
    replay = verify_code(world, pickup, issued.json())
    assert replay.json() == receipt and replay.headers["Idempotency-Replayed"] == "true"
    assert home_counts(world, "donor") == (1, 0, 0)


def home_counts(world, actor):
    response = world.client.get(HOME_PATH, headers=world.headers(actor))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    fields = {
        "role",
        "confirmed_pickups",
        "activity",
        "server_time",
    }
    expected_role = "DONOR" if "donor" in actor else "RECIPIENT"
    assert data["role"] == expected_role
    assert datetime.fromisoformat(data["server_time"]) == world.time[0]
    activity = data["activity"]
    if activity["active_pickups"]:
        fields.add("active_pickup")
        assert data["active_pickup"]["status"] == "ACTIVE"
        assert "pickup_phone" not in data["active_pickup"]
        assert "pickup" not in data["active_pickup"]
    if data["confirmed_pickups"]:
        fields.add("recent_handovers")
        assert all(item["status"] == "COMPLETED" for item in data["recent_handovers"])
    assert set(data) == fields
    expected_fields = {"active_pickups"}
    if expected_role == "DONOR":
        expected_fields.add("active_listings")
    assert set(activity) == expected_fields
    return (
        data["confirmed_pickups"],
        activity["active_pickups"],
        activity.get("active_listings"),
    )


def test_home_scope_and_read_only_activity(world):
    assert world.client.get(HOME_PATH).status_code == 401
    assert (
        world.client.get(HOME_PATH, headers=world.headers("admin")).status_code == 403
    )
    assert home_counts(world, "recipient") == (0, 0, None)
    donation = world.publish()
    pickup = post(world, donation).json()["id"]
    assert cancel(world, pickup).status_code == 200
    held = post(world, donation, actor="other_recipient").json()["id"]
    projected = world.client.get(
        HOME_PATH,
        headers=world.headers(),
        params={
            "organisation_id": world.organisations["other_recipient"],
            "role": "DONOR",
        },
    )
    assert projected.json()["activity"] == {"active_pickups": 0}
    with world.db.sessions.begin() as session:
        recipient = session.get(Organisation, world.organisations["other_recipient"])
        recipient.verification_status = "SUSPENDED"
    assert home_counts(world, "recipient") == (0, 0, None)
    assert home_counts(world, "other_recipient") == (0, 1, None)
    world.time[0] = DEADLINE
    assert home_counts(world, "donor") == (0, 0, 0)
    assert home_counts(world, "other_recipient") == (0, 0, None)
    with world.db.sessions.begin() as session:
        assert session.get(Reservation, held).status == "ACTIVE"
        session.execute(
            delete(OrganisationMember).where(
                OrganisationMember.user_id == world.actors["other_recipient"]
            )
        )
    assert (
        world.client.get(
            HOME_PATH, headers=world.headers("other_recipient")
        ).status_code
        == 403
    )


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
    assert donor_donations(
        world, {"view": "history", "status": "CANCELLED", "limit": 1}
    )["items"][0]["id"] == str(cancelled)
    assert (
        donor_donations(world, {"view": "active", "status": "CANCELLED"})["total"] == 0
    )


def test_attempt_and_issue_budgets_survive_reissues_and_fresh_service_instances(
    world, monkeypatch
):
    generated = iter([1, 1, 2, 3, 4])
    monkeypatch.setattr(
        "app.services.reservation_otp.randbelow", lambda _: next(generated)
    )
    donation = world.publish()
    pickup = post(world, donation).json()["id"]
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
    pickup = post(world, donation).json()["id"]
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
    assert pickup_states(world, donation) == ["EXPIRED"]


@pytest.mark.parametrize("competitor", ["same_key", "other_owner", "cancel", "expiry"])
def test_handover_races_have_one_terminal_transition(world, competitor):
    donation = world.publish()
    pickup = post(world, donation).json()["id"]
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
        assert pickup_states(world, donation) == [row.status]
    expected = (1, 0) if row.status == "COMPLETED" else (0, 0)
    assert home_counts(world, "donor")[:2] == expected
    assert home_counts(world, "recipient")[:2] == expected


def test_handover_rolls_back_counter_audit_and_attempt_if_receipt_write_fails(
    world, monkeypatch
):
    from app.services import reservation_otp

    donation = world.publish()
    monkeypatch.setattr("app.services.reservation_otp.randbelow", lambda _: 73)
    pickup = post(world, donation).json()["id"]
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
    assert pickup_states(world, donation) == ["ACTIVE"]
    assert home_counts(world, "donor") == (0, 1, 1)
    assert home_counts(world, "recipient") == (0, 1, None)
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


def test_private_real_pin_is_frozen_and_excluded_from_public_geography(world):
    target = UUID(world.location)
    exact = {"latitude": 28.613901, "longitude": 77.209001}
    save_recipient_location(
        world, latitude=exact["latitude"], longitude=exact["longitude"]
    )
    world.orgs.update_location(
        world.actors["donor"],
        target,
        LocationPatch(
            fixture={
                "city_id": "lake-city",
                "area_id": "lake-west",
                "source": "real",
                **exact,
            }
        ),
    )
    with world.db.sessions() as session:
        choices = fixtures(session, "lake-city", "lake-west")
        assert len(choices) == 2
        assert all(choice.point.model_dump() != exact for choice in choices)
    donation = world.publish()
    discovered = world.client.get(
        f"/api/v1/donations/discovery/{donation}?city_id=real&radius_km=5",
        headers=world.headers(),
    ).json()
    assert discovered["geography"]["marker"] != exact
    assert "private_pin" not in discovered
    pickup = post(world, donation).json()["id"]

    path = f"{PATH}/{pickup}/directions"
    directions = world.client.get(path, headers=world.headers())
    assert directions.headers["Cache-Control"] == "no-store"
    assert directions.json()["private_pin"] == exact
    assert directions.json()["destination"] == exact
    assert "Simulated" not in directions.json()["guidance"]
    assert (
        world.client.get(path, headers=world.headers("other_recipient")).status_code
        == 404
    )
    assert cancel(world, pickup).status_code == 200
    assert world.client.get(path, headers=world.headers()).status_code == 404


def test_real_discovery_filters_both_roles_and_keeps_the_frozen_coarse_marker(world):
    with world.db.sessions.begin() as session:
        world.cleanup["real_catalog"] = session.get(GeoCity, "real") is None
        for role in ("donor", "recipient", "other_recipient"):
            session.get(
                Organisation, world.organisations[role]
            ).verification_status = "PENDING"
    points = {
        "donor": {"latitude": 23.256123, "longitude": 77.412345},
        "recipient": {"latitude": 23.257123, "longitude": 77.416543},
        "other_recipient": {"latitude": 23.257123, "longitude": 78.016543},
    }
    for role, point in points.items():
        submitted, _ = world.orgs.submit_verification(
            world.actors[role],
            UUID(world.organisations[role]),
            f"submit-{role}",
            VerificationSubmission(
                fixture={"source": "real", **point},
                label=f"Synthetic {role}",
                expected_verification_version=0,
                publish_coarse_area=role != "donor",
            ),
        )
        if role == "donor":
            assert submitted.verification_status == "PENDING"
            assert submitted.review_state == "APPROVED"
            continue
        world.orgs.verify(
            world.actors["admin"],
            UUID(world.organisations[role]),
            f"approve-{role}",
            VerificationRequest(
                action="APPROVE",
                expected_status="PENDING",
                expected_version=submitted.verification_version,
                reason="REVIEW_COMPLETED",
            ),
        )

    primary = world.orgs.get_own(world.actors["donor"]).location_review.primary
    assert primary.city_id == "real"
    assert primary.marker.model_dump() != points["donor"]
    with world.db.sessions() as session:
        assert fixtures(session, "real", "real") == []
    locations = world.orgs.list_locations(
        world.actors["donor"], LocationFilters(real_only=True)
    )
    assert locations.total == 1

    def real_recipients():
        return (
            RecipientDiscovery(world.db, demo_mode=True)
            .read(
                world.actors["donor"],
                GeographicPageFilters(city_id="real", radius_km=5),
            )
            .items
        )

    (nearby,) = real_recipients()
    assert str(nearby.id) == world.organisations["recipient"]
    assert nearby.geography.marker.model_dump() != points["recipient"]

    target = UUID(world.location)
    world.orgs.update_location(
        world.actors["donor"],
        target,
        LocationPatch(fixture={"source": "real", **points["donor"]}),
    )
    donation = world.publish()
    path = f"/api/v1/donations/discovery/{donation}?city_id=real&radius_km=5"
    found = world.client.get(path, headers=world.headers())
    assert found.status_code == 200
    marker = found.json()["geography"]["marker"]
    assert marker != points["donor"]
    assert (
        world.client.get(path, headers=world.headers("other_recipient")).status_code
        == 404
    )
    assert post(world, donation, actor="other_recipient").status_code == 404
    pickup = post(world, donation).json()["id"]
    issued = issue_code(world, pickup).json()
    with pytest.raises(AuthError) as immutable:
        world.orgs.update_location(
            world.actors["donor"],
            target,
            LocationPatch(fixture={"source": "real", **points["other_recipient"]}),
        )
    assert immutable.value.code == "PICKUP_LOCATION_IMMUTABLE"
    assert (
        world.client.get(path, headers=world.headers()).json()["geography"]["marker"]
        == marker
    )
    directions_path = f"{PATH}/{pickup}/directions"
    directions = world.client.get(directions_path, headers=world.headers()).json()
    assert directions["private_pin"] == directions["destination"] == points["donor"]
    verified = world.orgs.get_own(world.actors["recipient"]).organisation
    changed, replay = world.orgs.submit_verification(
        world.actors["recipient"],
        UUID(world.organisations["recipient"]),
        "move-real-primary",
        VerificationSubmission(
            fixture={"source": "real", **points["other_recipient"]},
            label="New synthetic primary",
            expected_verification_version=verified.verification_version,
            publish_coarse_area=True,
        ),
    )
    assert not replay
    assert changed.verification_status == "VERIFIED"
    assert changed.review_state == "APPROVED"
    assert changed.verification_version == verified.verification_version + 1
    assert not real_recipients()
    assert world.client.get(path, headers=world.headers()).status_code == 404
    assert (
        world.client.get(directions_path, headers=world.headers()).json() == directions
    )
    assert verify_code(world, pickup, issued).status_code == 200


def test_whole_reservation_cancel_rebook_and_frozen_location(world):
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
    first = post(world, donation)
    assert first.status_code == 201, first.text
    assert first.headers["Idempotency-Replayed"] == "false"
    assert first.headers["Cache-Control"] == "no-store"
    receipt = first.json()
    pickup = receipt["id"]
    assert set(receipt) == {"id", "lifecycle", "created_at"}
    assert (
        post(world, donation, "duplicate").json()["error"]["code"]
        == "DONATION_ALREADY_RESERVED"
    )
    assert post(world, donation, actor="other_recipient").status_code == 409
    feed = "/api/v1/donations/discovery?city_id=lake-city"
    detail = f"/api/v1/donations/discovery/{donation}?city_id=lake-city"
    assert world.client.get(feed, headers=world.headers()).json()["total"] == 0
    assert world.client.get(detail, headers=world.headers()).json()[
        "has_active_reservation"
    ]
    assert (
        world.client.get(detail, headers=world.headers("other_recipient")).status_code
        == 404
    )
    with pytest.raises(AuthError) as immutable:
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
    assert immutable.value.code == "PICKUP_LOCATION_IMMUTABLE"
    assert world.client.get(f"{PATH}/{pickup}", headers=world.headers("member")).json()[
        "pickup"
    ] == {"label": "Fictional library", "address": "Fictional landing A, West Landing"}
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
    with pytest.raises(AuthError, match="current state"):
        world.donations.cancel(world.actors["donor"], donation, "donor-cancel")
    cancelled = cancel(world, pickup)
    assert cancelled.status_code == 200
    repeat = cancel(world, pickup)
    assert (
        repeat.headers["Idempotency-Replayed"] == "true"
        and repeat.json() == cancelled.json()
    )
    assert (
        world.client.get(feed, headers=world.headers("other_recipient")).json()["total"]
        == 1
    )
    other = post(world, donation, actor="other_recipient")
    assert other.status_code == 201
    second = other.json()["id"]
    directions = world.client.get(
        f"{PATH}/{second}/directions", headers=world.headers("other_recipient")
    )
    assert directions.headers["Cache-Control"] == "no-store"
    assert directions.json()["destination"] == {
        "latitude": 23.24753,
        "longitude": 77.33859,
    }
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )
    assert cancel(world, second, actor="other_recipient").status_code == 200
    assert sorted(pickup_states(world, donation)) == ["CANCELLED", "CANCELLED"]
    with pytest.raises(AuthError, match="current state"):
        world.donations.update(
            world.actors["donor"], donation, DonationPatch(items=[{"name": "Changed"}])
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
    world.time[0] = NOW + timedelta(days=2)
    delayed = post(world, donation)
    assert (
        delayed.headers["Idempotency-Replayed"] == "true" and delayed.json() == receipt
    )


@pytest.mark.parametrize("same_organisation", [False, True])
def test_competing_recipients_reserve_one_whole_donation(world, same_organisation):
    donation = world.publish()
    other = "second_owner" if same_organisation else "other_recipient"
    results = race(
        lambda: post(world, donation, "first"),
        lambda: post(world, donation, "second", other),
    )
    assert sorted(result.status_code for result in results) == [201, 409]
    loser = next(result for result in results if result.status_code == 409)
    assert loser.json()["error"]["code"] == "DONATION_ALREADY_RESERVED"
    assert pickup_states(world, donation) == ["ACTIVE"]
    with pytest.raises(IntegrityError, match="uq_reservations_whole_slot"):
        with world.db.sessions.begin() as session:
            winner = session.scalar(
                select(Reservation).where(Reservation.donation_id == str(donation))
            )
            different_org = next(
                org
                for actor, org in world.organisations.items()
                if "recipient" in actor and org != winner.recipient_org_id
            )
            session.add(
                Reservation(
                    donation_id=str(donation),
                    recipient_org_id=different_org,
                    status="ACTIVE",
                    expires_at=DEADLINE.replace(tzinfo=None),
                    created_at=NOW.replace(tzinfo=None),
                )
            )


def test_simultaneous_identical_retries_commit_one_receipt(world):
    donation = world.publish()
    first, second = race(lambda: post(world, donation), lambda: post(world, donation))
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert {
        response.headers["Idempotency-Replayed"] for response in (first, second)
    } == {"true", "false"}
    assert pickup_states(world, donation) == ["ACTIVE"]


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
def test_verified_primary_change_keeps_active_pickup_destination(world, role):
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
    pickup = post(world, donation).json()["id"]
    directions = f"{PATH}/{pickup}/directions"
    original = world.client.get(directions, headers=world.headers()).json()
    assert original["destination"] is not None
    target = UUID(world.organisations[role])
    data = VerificationSubmission(
        fixture={
            "city_id": "lake-city",
            "area_id": "lake-east",
            "site_id": "lake-east-a",
        },
        label="Synthetic primary",
        expected_verification_version=0,
    )
    decision, replay = world.orgs.submit_verification(
        world.actors[role], target, "change-primary", data
    )
    assert not replay
    assert (
        decision.verification_status,
        decision.review_state,
        decision.verification_version,
    ) == (
        "VERIFIED",
        "APPROVED",
        1,
    )
    assert world.orgs.get_own(world.actors[role]).location_review.primary.area_id == (
        "lake-east"
    )
    assert world.client.get(directions, headers=world.headers()).json() == original


@pytest.mark.parametrize("role", ["donor", "recipient"])
def test_suspension_hides_details_and_expiry_releases(world, role):
    donation = world.publish()
    pickup = post(world, donation).json()["id"]
    other_donation = world.publish()
    other_pickup = post(world, other_donation, "second").json()["id"]
    suspend(world, role)
    assert post(world, donation).status_code == (404 if role == "donor" else 409)
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )
    assert cancel(world, pickup).status_code == (200 if role == "donor" else 409)
    world.time[0] = DEADLINE
    for _ in range(1 if role == "donor" else 2):
        assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 1
    assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 0
    assert pickup_states(world, donation) == [
        "CANCELLED" if role == "donor" else "EXPIRED"
    ]
    assert pickup_states(world, other_donation) == ["EXPIRED"]
    expired = world.client.get(f"{PATH}/{other_pickup}", headers=world.headers()).json()
    assert expired["status"] == "EXPIRED" and expired["pickup"] is None


def test_expiry_race_and_logical_deadline_before_cleanup(world):
    donation = world.publish()
    pickup = post(world, donation).json()["id"]
    world.time[0] = DEADLINE
    at_deadline = world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()
    assert at_deadline["status"] == "EXPIRED" and at_deadline["pickup"] is None
    assert world.donations.get(world.actors["donor"], donation).status == "EXPIRED"
    assert pickup_states(world, donation) == ["ACTIVE"]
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
    assert pickup_states(world, donation) == [status]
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
                world.actors["donor"],
                donation,
                DonationPatch(items=[{"name": "Fictional salad"}]),
            )
        except AuthError as error:
            assert error.code == "DONATION_STATE_CONFLICT"

    result, _ = race(lambda: post(world, donation), edit)
    assert result.status_code == 201, result.text
    second = world.publish()
    concurrent, _ = race(
        lambda: post(world, second, "second"), lambda: suspend(world, "donor")
    )
    assert concurrent.status_code in {201, 404}
    if concurrent.status_code == 201:
        detail = world.client.get(
            f"{PATH}/{concurrent.json()['id']}", headers=world.headers()
        ).json()
        assert detail["pickup"] is None


def test_expiry_limits_one_transaction_and_projects_pending_rows(world):
    count = EXPIRY_BATCH_SIZE + 1
    # Seed an existing split listing directly. New publications cannot make split holds.
    donation = world.publish()
    with world.db.sessions.begin() as session:
        listing = session.get(Donation, str(donation))
        listing.food_items = None
        listing.food_name = "Fictional legacy meal"
        listing.category = "COOKED_VEG"
        listing.total_servings = listing.reserved_servings = count
        original = Reservation(
            donation_id=str(donation),
            recipient_org_id=world.organisations["recipient"],
            servings=1,
            status="ACTIVE",
            expires_at=DEADLINE.replace(tzinfo=None),
            created_at=NOW.replace(tzinfo=None),
        )
        session.add(original)
        session.flush()
        pickup = original.id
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
    world.time[0] = DEADLINE
    url = f"/api/v1/donations/{donation}/reservations"
    upcoming = world.client.get(url, headers=world.headers("donor")).json()
    assert upcoming["total"] == 0
    assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == EXPIRY_BATCH_SIZE
    with world.db.sessions() as session:
        assert session.get(Donation, str(donation)).reserved_servings == 1
    history = world.client.get(
        f"{url}?view=history", headers=world.headers("donor")
    ).json()
    assert history["total"] == count and all(
        item["status"] == "EXPIRED" for item in history["items"]
    )
    assert sweep_expired(world.db, DEADLINE.replace(tzinfo=None)) == 1
    with world.db.sessions() as session:
        assert session.get(Donation, str(donation)).reserved_servings == 0
    assert (
        world.client.get(f"{PATH}/{pickup}", headers=world.headers()).json()["pickup"]
        is None
    )
