from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, insert, select
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import Donation, FoodRequest, FoodSafetyRecord, Location, Organisation
from app.schemas.supply_demand import MAX_SERVINGS

pytestmark = pytest.mark.mysql
START = datetime(2035, 1, 1, 12, 0, 0, 123456)
END = START + timedelta(hours=2)


def make_location(organisation: Organisation) -> Location:
    return Location(
        organisation=organisation,
        label="Synthetic location",
        address_private="Synthetic fixture",
        latitude=Decimal("0"),
        longitude=Decimal("0"),
    )


def donation_values(organisation_id: str, location_id: str) -> dict:
    return {
        "donor_org_id": organisation_id,
        "location_id": location_id,
        "food_name": "Synthetic dish",
        "category": "COOKED_VEG",
        "total_servings": 10,
        "preparation_at": START,
        "collection_deadline": END,
    }


def request_values(organisation_id: str, location_id: str) -> dict:
    return {
        "recipient_org_id": organisation_id,
        "location_id": location_id,
        "requested_servings": 10,
        "capacity_servings": 8,
        "urgency": "LOW",
        "accepted_categories": ["COOKED_VEG"],
        "supported_storage": ["HOT_CONTROLLED"],
        "excluded_allergens": [],
        "availability_start": START,
        "availability_end": END,
        "max_distance_km": Decimal("1.234"),
    }


@pytest.fixture
def supply_demand(auth_database):
    with auth_database.sessions() as session:
        donor = Organisation(
            name="Synthetic donor", type="DONOR", verification_status="VERIFIED"
        )
        recipient = Organisation(
            name="Synthetic recipient", type="RECIPIENT", verification_status="VERIFIED"
        )
        pickup = make_location(donor)
        destination = make_location(recipient)
        session.add_all([pickup, destination])
        session.flush()
        donation = Donation(**donation_values(donor.id, pickup.id))
        declaration = FoodSafetyRecord(
            donation=donation,
            storage_requirement="HOT_CONTROLLED",
            handling_declaration="Synthetic demo only",
            allergen_codes=["MILK"],
            allergens_known=True,
            donor_attested_at=START,
        )
        request = FoodRequest(**request_values(recipient.id, destination.id))
        session.add_all([declaration, request])
        session.flush()
        yield session, donation, declaration, request


def assert_mysql_error(error: DBAPIError, code: int, name: str | None = None) -> None:
    assert error.orig.args[0] == code
    if name is not None:
        assert name in str(error.orig)


def test_valid_orm_round_trip_and_defaults(supply_demand):
    session, donation, declaration, request = supply_demand
    session.expire_all()
    for row in (donation, declaration, request):
        assert str(UUID(row.id, version=4)) == row.id
        assert abs(row.created_at - datetime.now(UTC).replace(tzinfo=None)) < timedelta(
            minutes=1
        )
        assert row.created_at == row.updated_at
    assert (
        donation.preparation_at
        == declaration.donor_attested_at
        == request.availability_start
        == START
    )
    assert donation.collection_deadline == request.availability_end == END
    assert donation.safety_record is declaration
    assert declaration.allergens_known == 1
    assert declaration.allergen_codes == ["MILK"]
    assert request.accepted_categories == ["COOKED_VEG"]
    assert request.supported_storage == ["HOT_CONTROLLED"]
    assert request.excluded_allergens == []
    assert request.max_distance_km == Decimal("1.234")
    for row in (donation, request):
        assert (row.lifecycle, row.reserved_servings, row.completed_servings) == (
            "OPEN",
            0,
            0,
        )
    assert request.open_slot == 1
    original = donation.created_at
    donation.food_name = "Updated synthetic dish"
    session.flush()
    session.refresh(donation)
    assert donation.created_at == original < donation.updated_at


def test_valid_signed_int_and_decimal_boundaries(supply_demand):
    session, donation, _, request = supply_demand
    donation.total_servings = request.requested_servings = request.capacity_servings = (
        MAX_SERVINGS
    )
    donation.reserved_servings = request.reserved_servings = MAX_SERVINGS - 1
    donation.completed_servings = request.completed_servings = 1
    request.max_distance_km = Decimal("99999.999")
    session.flush()
    session.expire_all()
    assert donation.reserved_servings + donation.completed_servings == MAX_SERVINGS
    assert (
        request.reserved_servings + request.completed_servings
        == request.capacity_servings
        == MAX_SERVINGS
    )
    assert request.max_distance_km == Decimal("99999.999")
    request.max_distance_km = Decimal("0.001")
    session.flush()
    session.refresh(request)
    assert request.max_distance_km == Decimal("0.001")


@pytest.mark.parametrize(
    ("record", "fields", "constraint"),
    [
        (0, {"total_servings": 0}, "ck_donations_total_servings"),
        (0, {"reserved_servings": -1}, "ck_donations_serving_counters"),
        (0, {"completed_servings": -1}, "ck_donations_serving_counters"),
        (
            0,
            {"completed_servings": 5, "reserved_servings": 6},
            "ck_donations_serving_counters",
        ),
        (
            0,
            {
                "total_servings": MAX_SERVINGS,
                "completed_servings": MAX_SERVINGS,
                "reserved_servings": MAX_SERVINGS,
            },
            "ck_donations_serving_counters",
        ),
        (0, {"category": "cooked_veg"}, "ck_donations_category"),
        (0, {"category": "COOKED_VEG "}, "ck_donations_category"),
        (0, {"lifecycle": "open"}, "ck_donations_lifecycle"),
        (0, {"food_name": " "}, "ck_donations_food_name"),
        (0, {"collection_deadline": START}, "ck_donations_time_window"),
        (
            1,
            {"storage_requirement": "hot_controlled"},
            "ck_food_safety_records_storage_requirement",
        ),
        (
            1,
            {"handling_declaration": " "},
            "ck_food_safety_records_handling_declaration",
        ),
        (1, {"allergens_known": 2}, "ck_food_safety_records_allergens_known"),
        (1, {"allergens_known": 0}, "ck_food_safety_records_unknown_allergens"),
        (2, {"requested_servings": 0}, "ck_food_requests_serving_capacity"),
        (2, {"capacity_servings": 0}, "ck_food_requests_serving_capacity"),
        (2, {"capacity_servings": 11}, "ck_food_requests_serving_capacity"),
        (2, {"reserved_servings": -1}, "ck_food_requests_serving_counters"),
        (2, {"completed_servings": -1}, "ck_food_requests_serving_counters"),
        (
            2,
            {"reserved_servings": 7, "completed_servings": 2},
            "ck_food_requests_serving_counters",
        ),
        (
            2,
            {
                "requested_servings": MAX_SERVINGS,
                "capacity_servings": MAX_SERVINGS,
                "reserved_servings": MAX_SERVINGS,
                "completed_servings": 1,
            },
            "ck_food_requests_serving_counters",
        ),
        (2, {"urgency": "high"}, "ck_food_requests_urgency"),
        (2, {"urgency": "URGENT"}, "ck_food_requests_urgency"),
        (2, {"lifecycle": "PENDING"}, "ck_food_requests_lifecycle"),
        (
            2,
            {"availability_end": START - timedelta(seconds=1)},
            "ck_food_requests_time_window",
        ),
        (2, {"max_distance_km": Decimal("0")}, "ck_food_requests_max_distance"),
        (2, {"max_distance_km": Decimal("-1")}, "ck_food_requests_max_distance"),
    ],
)
def test_mysql_checks_reject_invalid_raw_updates(
    supply_demand, record, fields, constraint
):
    session, *rows = supply_demand
    row = rows[record]
    assignments = ", ".join(f"{field} = %s" for field in fields)
    with pytest.raises(DBAPIError) as caught:
        session.connection().exec_driver_sql(
            f"UPDATE {row.__tablename__} SET {assignments} WHERE id = %s",
            (*fields.values(), row.id),
        )
    assert_mysql_error(caught.value, 3819, constraint)


@pytest.mark.parametrize(
    ("column", "code"),
    [
        ("allergen_codes", "MILK"),
        ("accepted_categories", "COOKED_VEG"),
        ("supported_storage", "HOT_CONTROLLED"),
        ("excluded_allergens", "MILK"),
    ],
)
@pytest.mark.parametrize(
    "bad_json",
    [
        '["{lower}"]',
        '["{code}","{code}"]',
        "[2]",
        "[true]",
        "[null]",
        "null",
        "{{}}",
        '"{code}"',
        '["{code} "]',
        '["OTHER"]',
    ],
)
def test_mysql_json_schema_rejects_invalid_values(
    supply_demand, column, code, bad_json
):
    session, _, declaration, request = supply_demand
    row = declaration if column == "allergen_codes" else request
    table = row.__tablename__
    with pytest.raises(DBAPIError) as caught:
        session.connection().exec_driver_sql(
            f"UPDATE {table} SET {column} = %s WHERE id = %s",
            (bad_json.format(lower=code.lower(), code=code), row.id),
        )
    assert_mysql_error(caught.value, 3819, f"ck_{table}_{column}")


@pytest.mark.parametrize("column", ["accepted_categories", "supported_storage"])
def test_mysql_requires_nonempty_compatibility(supply_demand, column):
    session, _, _, request = supply_demand
    with pytest.raises(DBAPIError) as caught:
        session.connection().exec_driver_sql(
            f"UPDATE food_requests SET {column} = '[]' WHERE id = %s", (request.id,)
        )
    assert_mysql_error(caught.value, 3819, f"ck_food_requests_{column}")


@pytest.mark.parametrize(("bad", "code"), [(None, 1048), ("[", 3140)])
def test_mysql_rejects_sql_null_and_invalid_json_syntax(supply_demand, bad, code):
    session, _, declaration, _ = supply_demand
    with pytest.raises(DBAPIError) as caught:
        session.connection().exec_driver_sql(
            "UPDATE food_safety_records SET allergen_codes = %s WHERE id = %s",
            (bad, declaration.id),
        )
    assert_mysql_error(caught.value, code)


def test_mysql_accepts_explicit_unknown_allergens(supply_demand):
    session, _, declaration, _ = supply_demand
    declaration.allergens_known = False
    declaration.allergen_codes = []
    session.flush()
    session.refresh(declaration)
    assert declaration.allergens_known == 0
    assert declaration.allergen_codes == []


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("donations", "total_servings"),
        ("food_requests", "requested_servings"),
        ("donations", "completed_servings"),
        ("food_requests", "reserved_servings"),
    ],
)
def test_signed_int_overflow_fails_in_strict_sql_mode(supply_demand, table, column):
    session, donation, _, request = supply_demand
    row = donation if table == "donations" else request
    sql_mode = (
        session.connection()
        .exec_driver_sql("SELECT @@SESSION.sql_mode")
        .scalar_one()
        .split(",")
    )
    assert {"STRICT_TRANS_TABLES", "STRICT_ALL_TABLES"}.intersection(sql_mode)
    with pytest.raises(DBAPIError) as caught:
        session.connection().exec_driver_sql(
            f"UPDATE {table} SET {column} = %s WHERE id = %s",
            (MAX_SERVINGS + 1, row.id),
        )
    assert_mysql_error(caught.value, 1264)


@pytest.mark.parametrize(
    ("record", "column"),
    [
        (0, "donor_org_id"),
        (0, "location_id"),
        (1, "donation_id"),
        (2, "recipient_org_id"),
        (2, "location_id"),
    ],
)
def test_supply_demand_foreign_keys_require_existing_parents(
    supply_demand, record, column
):
    session, *rows = supply_demand
    row = rows[record]
    with pytest.raises(IntegrityError) as caught:
        session.connection().exec_driver_sql(
            f"UPDATE {row.__tablename__} SET {column} = %s WHERE id = %s",
            (str(uuid4()), row.id),
        )
    assert_mysql_error(caught.value, 1452)


def test_simple_foreign_keys_allow_existing_location_owned_by_another_org(
    supply_demand,
):
    session, donation, _, request = supply_demand
    other = Location(
        organisation_id=request.recipient_org_id,
        label="Synthetic other location",
        address_private="Synthetic",
        latitude=Decimal("0"),
        longitude=Decimal("0"),
    )
    session.add(other)
    session.flush()
    donation.location_id = other.id
    session.flush()
    session.refresh(donation)
    assert donation.donor_org_id != donation.location.organisation_id


@pytest.mark.parametrize("parent", ["organisation", "location", "donation"])
def test_supply_demand_children_restrict_parent_deletion(supply_demand, parent):
    session, donation, _, request = supply_demand
    model, entity_id = {
        "organisation": (Organisation, request.recipient_org_id),
        "location": (Location, request.location_id),
        "donation": (Donation, donation.id),
    }[parent]
    with pytest.raises(IntegrityError) as caught:
        session.execute(delete(model).where(model.id == entity_id))
    assert_mysql_error(caught.value, 1451)


def test_one_declaration_per_donation(supply_demand):
    session, donation, _, _ = supply_demand
    with pytest.raises(IntegrityError) as caught:
        session.execute(
            insert(FoodSafetyRecord).values(
                donation_id=donation.id,
                storage_requirement="AMBIENT",
                handling_declaration="Synthetic duplicate",
                allergen_codes=[],
                allergens_known=True,
                donor_attested_at=START,
            )
        )
    assert_mysql_error(caught.value, 1062, "uq_food_safety_records_donation_id")


def test_terminal_history_release_and_independent_location(supply_demand):
    session, _, _, first = supply_demand
    values = request_values(first.recipient_org_id, first.location_id)
    with pytest.raises(IntegrityError) as caught, session.begin_nested():
        session.execute(insert(FoodRequest).values(**values))
    assert_mysql_error(caught.value, 1062, "uq_food_requests_open_slot")
    first.lifecycle = "EXPIRED"
    session.flush()
    replacement = FoodRequest(**values)
    history = [
        FoodRequest(**values, lifecycle=state)
        for state in ("EXPIRED", "CANCELLED", "CLOSED")
        for _ in range(2)
    ]
    another_location = make_location(first.recipient)
    session.add(another_location)
    session.flush()
    independent = FoodRequest(**(values | {"location_id": another_location.id}))
    session.add_all([replacement, independent, *history])
    session.flush()
    session.expire_all()
    assert first.open_slot is None
    assert all(row.open_slot is None for row in history)
    assert independent.open_slot == replacement.open_slot == 1


def test_two_concurrent_transactions_compete_for_one_open_request(auth_database):
    with auth_database.sessions.begin() as session:
        recipient = Organisation(
            name="Synthetic concurrent recipient",
            type="RECIPIENT",
            verification_status="VERIFIED",
        )
        location = make_location(recipient)
        session.add(location)
        session.flush()
        org_id, location_id = recipient.id, location.id

    start = Barrier(2, timeout=5)

    def compete() -> bool:
        try:
            with auth_database.engine.begin() as connection:
                start.wait()
                connection.execute(
                    insert(FoodRequest).values(**request_values(org_id, location_id))
                )
            return True
        except IntegrityError as error:
            assert_mysql_error(error, 1062, "uq_food_requests_open_slot")
            return False

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(compete) for _ in range(2)]
            assert sorted(future.result(timeout=10) for future in futures) == [
                False,
                True,
            ]
        with auth_database.engine.connect() as connection:
            assert (
                len(
                    connection.execute(
                        select(FoodRequest.id).where(
                            FoodRequest.recipient_org_id == org_id,
                            FoodRequest.location_id == location_id,
                            FoodRequest.open_slot == 1,
                        )
                    ).all()
                )
                == 1
            )
    finally:
        with auth_database.engine.begin() as connection:
            connection.execute(
                delete(FoodRequest).where(FoodRequest.recipient_org_id == org_id)
            )
            connection.execute(delete(Location).where(Location.id == location_id))
            connection.execute(delete(Organisation).where(Organisation.id == org_id))
