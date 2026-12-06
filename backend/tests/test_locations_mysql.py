from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event
from uuid import UUID

import pytest
from sqlalchemy import event
from test_locations import assert_error
from test_organisations_mysql import LOC_PATH, onboard
from test_organisations_mysql import world as world

from app.models import Location, Organisation, OrganisationMember
from app.schemas.organisations import LocationFilters
from app.services.organisations import OrganisationService

pytestmark = pytest.mark.mysql
TICK = datetime(2035, 1, 1)


def add_location(session, organisation, label, *, created_at=TICK):
    row = Location(
        organisation_id=organisation,
        label=label,
        address_private="Synthetic private fixture",
        latitude=0,
        longitude=0,
        created_at=created_at,
    )
    session.add(row)
    session.flush()
    return {"id": row.id, "label": label}


def empty_page(limit=20, offset=0):
    return {"items": [], "limit": limit, "offset": offset, "total": 0}


@pytest.mark.parametrize("role", ["DONOR", "RECIPIENT"])
@pytest.mark.parametrize("status", ["PENDING", "VERIFIED", "REJECTED", "SUSPENDED"])
def test_owner_and_member_get_minimal_org_scoped_projection(
    world, auth_database, role, status
):
    client, actor, headers, _, _ = world
    owner, member, foreign_owner = (actor(role) for _ in range(3))
    org_id = onboard(client, headers(owner), role).json()["id"]
    foreign_id = onboard(client, headers(foreign_owner), role).json()["id"]
    with auth_database.sessions.begin() as session:
        session.get(Organisation, org_id).verification_status = status
        session.add(
            OrganisationMember(
                user_id=member,
                organisation_id=org_id,
                membership_role="MEMBER",
            )
        )
        own = add_location(session, org_id, "Synthetic own label")
        foreign = add_location(session, foreign_id, "Synthetic foreign label")

    for caller, expected in ((owner, own), (member, own), (foreign_owner, foreign)):
        response = client.get(LOC_PATH, headers=headers(caller))
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert response.json() == empty_page() | {"items": [expected], "total": 1}
        assert "Synthetic private fixture" not in response.text
        assert "address_private" not in response.text


@pytest.mark.parametrize("role", ["ADMIN", "COLLECTOR"])
def test_admin_and_collector_cannot_list_locations(world, role):
    client, actor, headers, _, _ = world
    assert_error(client.get(LOC_PATH, headers=headers(actor(role))), 403, "FORBIDDEN")


@pytest.mark.parametrize("role", ["DONOR", "RECIPIENT"])
def test_absent_or_mismatched_membership_returns_empty_page(world, auth_database, role):
    client, actor, headers, _, _ = world
    unattached = actor(role)
    other_role = "DONOR" if role == "RECIPIENT" else "RECIPIENT"
    owner = actor(other_role)
    org_id = onboard(client, headers(owner), other_role).json()["id"]
    with auth_database.sessions.begin() as session:
        add_location(session, org_id, "Synthetic mismatched label")
    path = f"{LOC_PATH}?limit=1&offset=7"
    assert client.get(path, headers=headers(unattached)).json() == empty_page(1, 7)
    with auth_database.sessions.begin() as session:
        session.add(
            OrganisationMember(
                user_id=unattached,
                organisation_id=org_id,
                membership_role="MEMBER",
            )
        )
    response = client.get(path, headers=headers(unattached))
    assert response.status_code == 200
    assert response.json() == empty_page(1, 7)


def test_missing_invalid_and_disabled_auth_preserve_challenge(world):
    client, actor, headers, _, _ = world
    for auth in (
        {},
        {"Authorization": "Bearer invalid"},
        headers(actor("DONOR", active=False)),
    ):
        response = client.get(LOC_PATH, headers=auth)
        assert_error(response, 401, "INVALID_CREDENTIALS")
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_pagination_resolves_ties_and_preserves_scoped_total(world, auth_database):
    client, actor, headers, _, _ = world
    owner, foreign_owner = actor("DONOR"), actor("DONOR")
    own = onboard(client, headers(owner)).json()["id"]
    foreign = onboard(client, headers(foreign_owner)).json()["id"]
    assert client.get(LOC_PATH, headers=headers(owner)).json() == empty_page()
    with auth_database.sessions.begin() as session:
        left = add_location(session, own, "Synthetic tie one")
        right = add_location(session, own, "Synthetic tie two")
        newest = add_location(
            session, own, "Synthetic newest", created_at=TICK + timedelta(seconds=1)
        )
        add_location(
            session,
            foreign,
            "Synthetic foreign newest",
            created_at=TICK + timedelta(seconds=2),
        )
    ordered = [newest, *sorted((left, right), key=lambda row: row["id"], reverse=True)]
    for offset, expected in ((0, ordered[:2]), (2, ordered[2:]), (10_000, [])):
        response = client.get(
            f"{LOC_PATH}?limit=2&offset={offset}", headers=headers(owner)
        )
        assert response.status_code == 200
        assert response.json() == {
            "items": expected,
            "limit": 2,
            "offset": offset,
            "total": 3,
        }


def test_private_location_contract_and_new_location_discovery(world, auth_database):
    client, actor, headers, _, _ = world
    owner, member, other_owner, admin = (
        actor(role) for role in ("DONOR", "DONOR", "DONOR", "ADMIN")
    )
    own = onboard(client, headers(owner)).json()["id"]
    onboard(client, headers(other_owner))
    with auth_database.sessions.begin() as session:
        session.add(
            OrganisationMember(
                user_id=member, organisation_id=own, membership_role="MEMBER"
            )
        )
    payload = {
        "organisation_id": own,
        "label": "Synthetic new site",
        "address_private": "Synthetic private address",
        "latitude": 0,
        "longitude": 0,
    }
    created = client.post(LOC_PATH, headers=headers(owner), json=payload)
    assert created.status_code == 201
    location = created.json()
    assert location == payload | {"id": location["id"]}
    path = f"{LOC_PATH}/{UUID(location['id'])}"
    assert client.get(path, headers=headers(member)).json() == location
    assert_error(client.get(path, headers=headers(admin)), 404, "NOT_FOUND")
    assert_error(client.get(path, headers=headers(other_owner)), 404, "NOT_FOUND")
    updated = client.patch(
        path, headers=headers(owner), json={"label": "Synthetic updated site"}
    )
    assert updated.status_code == 200
    assert updated.json() == location | {"label": "Synthetic updated site"}
    assert client.get(LOC_PATH, headers=headers(member)).json() == empty_page() | {
        "items": [{"id": location["id"], "label": "Synthetic updated site"}],
        "total": 1,
    }


def test_location_count_and_page_share_snapshot_during_insert(world, auth_database):
    client, actor, headers, _, _ = world
    owner = actor("DONOR")
    organisation = onboard(client, headers(owner)).json()["id"]
    with auth_database.sessions.begin() as session:
        original = add_location(session, organisation, "Synthetic original")

    counted = Event()
    inserted = Event()
    engine = auth_database.engine

    def pause_after_count(_connection, _cursor, statement, _params, _context, _many):
        if "count(" in statement.lower() and "FROM locations" in statement:
            counted.set()
            assert inserted.wait(2)

    def insert_after_count():
        try:
            assert counted.wait(2)
            with auth_database.sessions.begin() as session:
                return add_location(
                    session,
                    organisation,
                    "Synthetic concurrent",
                    created_at=TICK + timedelta(seconds=1),
                )
        finally:
            inserted.set()

    service = OrganisationService(auth_database)
    event.listen(engine, "after_cursor_execute", pause_after_count)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(insert_after_count)
            snapshot = service.list_locations(owner, LocationFilters())
            added = writer.result(timeout=5)
    finally:
        event.remove(engine, "after_cursor_execute", pause_after_count)
    assert snapshot.model_dump(mode="json") == empty_page() | {
        "items": [original],
        "total": 1,
    }
    assert service.list_locations(owner, LocationFilters()).model_dump(
        mode="json"
    ) == empty_page() | {
        "items": [added, original],
        "total": 2,
    }
