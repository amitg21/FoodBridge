from datetime import UTC, datetime
from decimal import Decimal
from io import StringIO
from json import JSONDecodeError, dumps, loads
from pathlib import Path
from re import sub
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import ValidationError
from sqlalchemy import CheckConstraint

from alembic import command
from app.models import AuditLog, Donation, FoodRequest, FoodSafetyRecord
from app.schemas.supply_demand import (
    MAX_SERVINGS,
    SUPPLY_DEMAND_AUDIT,
    DonationCreate,
    FoodRequestCreate,
)

START = "2035-01-01T09:00:00.123456+05:30"
END = "2035-01-01T04:00:00Z"


@pytest.fixture
def donation_body():
    return {
        "location_id": str(uuid4()),
        "food_name": "  Synthetic dish  ",
        "category": "COOKED_VEG",
        "total_servings": MAX_SERVINGS,
        "preparation_at": START,
        "collection_deadline": END,
        "safety": {
            "storage_requirement": "HOT_CONTROLLED",
            "handling_declaration": "  Synthetic demo only  ",
            "allergen_codes": [],
            "allergens_known": True,
            "attested": True,
        },
    }


@pytest.fixture
def request_body():
    return {
        "location_id": str(uuid4()),
        "requested_servings": MAX_SERVINGS,
        "capacity_servings": MAX_SERVINGS,
        "urgency": "LOW",
        "accepted_categories": ["COOKED_VEG", "BAKED_GOODS"],
        "supported_storage": ["HOT_CONTROLLED"],
        "excluded_allergens": [],
        "availability_start": START,
        "availability_end": END,
        "max_distance_km": 1.234,
    }


def test_valid_payloads_and_utc(donation_body, request_body):
    # FastAPI normally hands Pydantic the decoded JSON object.
    donation = DonationCreate.model_validate(loads(dumps(donation_body)))
    request = FoodRequestCreate.from_json_body(dumps(request_body).encode())
    assert donation.food_name == "Synthetic dish"
    assert donation.safety.handling_declaration == "Synthetic demo only"
    assert donation.safety.allergens_known and donation.safety.allergen_codes == []
    assert request.excluded_allergens == []
    assert donation.total_servings == request.capacity_servings == MAX_SERVINGS
    assert request.max_distance_km == Decimal("1.234")
    expected = datetime(2035, 1, 1, 3, 30, 0, 123456, tzinfo=UTC)
    assert donation.preparation_at == request.availability_start == expected
    assert (
        donation.model_dump(mode="json")["preparation_at"]
        == "2035-01-01T03:30:00.123456Z"
    )


@pytest.mark.parametrize(
    "value", [0, -1, MAX_SERVINGS + 1, "10", True, 10.0, 1.1, None]
)
def test_servings_are_bounded_strict_json_integers(donation_body, request_body, value):
    with pytest.raises(ValidationError, match="total_servings"):
        DonationCreate.model_validate(
            loads(dumps(donation_body | {"total_servings": value}))
        )
    for field in ("requested_servings", "capacity_servings"):
        with pytest.raises(ValidationError, match=field):
            FoodRequestCreate.from_json_body(dumps(request_body | {field: value}))


@pytest.mark.parametrize(
    "token",
    [
        "0",
        "-1",
        "100000",
        '"1.5"',
        "true",
        "null",
        "NaN",
        "Infinity",
        "-Infinity",
        "0.0009",
        "1.2345",
        "1.00000000000000001",
        "1.0000",
        "1e400",
    ],
)
def test_exact_json_distance_rejects_invalid_number_tokens(request_body, token):
    body = dumps(request_body).replace(
        '"max_distance_km": 1.234', f'"max_distance_km": {token}'
    )
    with pytest.raises(ValidationError, match="max_distance_km"):
        FoodRequestCreate.from_json_body(body)


@pytest.mark.parametrize("distance", [0.001, 5, 99999.999])
def test_distance_storage_bounds(request_body, distance):
    payload = dumps(request_body | {"max_distance_km": distance})
    assert FoodRequestCreate.from_json_body(payload).max_distance_km == Decimal(
        str(distance)
    )
    assert FoodRequestCreate.model_validate(loads(payload)).max_distance_km == Decimal(
        str(distance)
    )


def test_malformed_json_body():
    with pytest.raises(JSONDecodeError):
        FoodRequestCreate.from_json_body(b'{"max_distance_km":')
    with pytest.raises(ValueError, match="JSON number is outside"):
        FoodRequestCreate.from_json_body(b'{"max_distance_km":1e999999999999999999999}')


@pytest.mark.parametrize(
    "invalid",
    [
        "2035-01-01T04:00:00",
        2051308800,
        "2051308800",
        None,
        "2035-01-01T03:30:00.1234567Z",
        "2035-01-01T03:30:00+00:60",
        "0999-12-31T23:59:59Z",
    ],
)
def test_rejects_invalid_timestamp_tokens(donation_body, request_body, invalid):
    fields = (
        ("collection_deadline",)
        if invalid is None
        else ("preparation_at", "collection_deadline")
    )
    for field in fields:
        with pytest.raises(ValidationError, match=field):
            DonationCreate.model_validate(
                loads(dumps(donation_body | {field: invalid}))
            )
    for field in ("availability_start", "availability_end"):
        with pytest.raises(ValidationError, match=field):
            FoodRequestCreate.from_json_body(dumps(request_body | {field: invalid}))


def test_inconsistent_windows_and_capacity(donation_body, request_body):
    same_instant = "2035-01-01T03:30:00.123456Z"
    with pytest.raises(ValidationError, match="Collection deadline"):
        DonationCreate.model_validate(
            donation_body | {"collection_deadline": same_instant}
        )
    with pytest.raises(ValidationError, match="Availability end"):
        FoodRequestCreate.model_validate(
            request_body | {"availability_end": same_instant}
        )
    with pytest.raises(ValidationError, match="Capacity cannot"):
        FoodRequestCreate.model_validate(
            request_body | {"requested_servings": 10, "capacity_servings": 11}
        )


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("category", "cooked_veg"),
        ("category", None),
        ("food_name", "  "),
        ("food_name", "name\x00"),
        ("food_name", "\tdish"),
        ("food_name", "x" * 161),
    ],
)
def test_donation_category_and_name_are_controlled(donation_body, field, bad):
    with pytest.raises(ValidationError, match=field):
        DonationCreate.model_validate(donation_body | {field: bad})


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("urgency", "low"),
        ("urgency", None),
        ("accepted_categories", []),
        ("accepted_categories", ["COOKED_VEG"] * 2),
        ("accepted_categories", [1]),
        ("accepted_categories", ["cooked_veg"]),
        ("accepted_categories", "COOKED_VEG"),
        ("supported_storage", None),
        ("supported_storage", []),
        ("supported_storage", ["HOT_CONTROLLED"] * 2),
        ("supported_storage", ["OTHER"]),
        ("excluded_allergens", ["MILK"] * 2),
        ("excluded_allergens", ["milk"]),
        ("excluded_allergens", {"MILK": True}),
        ("excluded_allergens", None),
    ],
)
def test_request_compatibility_requires_explicit_valid_arrays(request_body, field, bad):
    with pytest.raises(ValidationError, match=field):
        FoodRequestCreate.from_json_body(dumps(request_body | {field: bad}))


def test_excluded_allergens_field_is_required(request_body):
    del request_body["excluded_allergens"]
    with pytest.raises(ValidationError, match="excluded_allergens"):
        FoodRequestCreate.model_validate(request_body)


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("storage_requirement", "hot_controlled"),
        ("handling_declaration", " "),
        ("handling_declaration", "phrase\x00"),
        ("handling_declaration", "phrase\n"),
        ("handling_declaration", "x" * 501),
        ("allergen_codes", ["MILK", "MILK"]),
        ("allergen_codes", ["UNKNOWN"]),
        ("allergen_codes", [False]),
        ("allergen_codes", "MILK"),
        ("allergen_codes", None),
        ("allergens_known", 0),
        ("allergens_known", None),
        ("attested", False),
        ("attested", 1),
        ("attested", "true"),
        ("attested", None),
        ("donor_attested_at", END),
    ],
)
def test_donor_declaration_rejects_invalid_and_server_fields(donation_body, field, bad):
    donation_body["safety"][field] = bad
    with pytest.raises(ValidationError):
        DonationCreate.model_validate(loads(dumps(donation_body)))


def test_unknown_allergens_are_explicit(donation_body):
    donation_body["safety"]["allergens_known"] = False
    assert DonationCreate.model_validate(donation_body).safety.allergens_known is False
    donation_body["safety"]["allergen_codes"] = ["MILK"]
    with pytest.raises(ValidationError, match="Unknown allergens"):
        DonationCreate.model_validate(donation_body)
    donation_body["safety"]["allergens_known"] = True
    assert DonationCreate.model_validate(donation_body).safety.allergen_codes == [
        "MILK"
    ]
    del donation_body["safety"]["allergens_known"]
    with pytest.raises(ValidationError, match="allergens_known"):
        DonationCreate.model_validate(donation_body)


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "donor_org_id",
        "recipient_org_id",
        "reserved_servings",
        "completed_servings",
        "lifecycle",
        "open_slot",
        "created_at",
        "updated_at",
        "donor_attested_at",
    ],
)
def test_creation_rejects_server_controlled_fields(donation_body, request_body, field):
    with pytest.raises(ValidationError, match=field):
        DonationCreate.model_validate(donation_body | {field: 1})
    with pytest.raises(ValidationError, match=field):
        FoodRequestCreate.from_json_body(dumps(request_body | {field: 1}))


@pytest.mark.parametrize(
    ("action", "entity", "metadata", "expected"),
    [
        ("DONATION_CREATED", "donation", {}, {"to_lifecycle": "OPEN"}),
        ("FOOD_REQUEST_CREATED", "food_request", {}, {"to_lifecycle": "OPEN"}),
        (
            "DONATION_UPDATED",
            "donation",
            {"changed_fields": ["total_servings", "food_name"]},
            {"changed_fields": ["food_name", "total_servings"]},
        ),
        (
            "FOOD_REQUEST_UPDATED",
            "food_request",
            {"changed_fields": ["urgency", "capacity_servings"]},
            {"changed_fields": ["capacity_servings", "urgency"]},
        ),
        (
            "DONATION_CANCELLED",
            "donation",
            {"from_lifecycle": "OPEN"},
            {
                "from_lifecycle": "OPEN",
                "to_lifecycle": "CANCELLED",
                "reason_code": "OWNER_CANCELLED",
            },
        ),
        (
            "FOOD_REQUEST_CANCELLED",
            "food_request",
            {"from_lifecycle": "OPEN"},
            {
                "from_lifecycle": "OPEN",
                "to_lifecycle": "CANCELLED",
                "reason_code": "OWNER_CANCELLED",
            },
        ),
        (
            "DONATION_EXPIRED",
            "donation",
            {"from_lifecycle": "OPEN"},
            {
                "from_lifecycle": "OPEN",
                "to_lifecycle": "EXPIRED",
                "reason_code": "COLLECTION_DEADLINE_ELAPSED",
            },
        ),
        (
            "FOOD_REQUEST_EXPIRED",
            "food_request",
            {"from_lifecycle": "OPEN"},
            {
                "from_lifecycle": "OPEN",
                "to_lifecycle": "EXPIRED",
                "reason_code": "AVAILABILITY_ENDED",
            },
        ),
    ],
)
def test_audit_contract_can_supply_existing_audit_log(
    action, entity, metadata, expected
):
    organisation, target, actor = (str(uuid4()) for _ in range(3))
    actor = None if action.endswith("_EXPIRED") else actor
    event = SUPPLY_DEMAND_AUDIT.validate_python(
        {
            "action": action,
            "entity_id": target,
            "actor_user_id": actor,
            "sanitized_metadata": {"organisation_id": organisation} | metadata,
        }
    )
    row = AuditLog(**event.log_fields())
    assert (row.action, row.entity_type, row.entity_id, row.actor_user_id) == (
        action,
        entity,
        target,
        actor,
    )
    assert row.sanitized_metadata == {"organisation_id": organisation} | expected


@pytest.mark.parametrize(
    ("action", "metadata", "system"),
    [
        ("DONATION_CREATED", {"handling_declaration": "Synthetic note"}, False),
        ("DONATION_CREATED", {"latitude": 41}, False),
        ("DONATION_CREATED", {"token": "synthetic"}, False),
        ("DONATION_CREATED", {}, True),
        ("DONATION_UPDATED", {"changed_fields": ["food_name", "food_name"]}, False),
        ("DONATION_UPDATED", {"changed_fields": ["address_private"]}, False),
        (
            "DONATION_UPDATED",
            {"changed_fields": {"food_name": "Synthetic note"}},
            False,
        ),
        ("FOOD_REQUEST_UPDATED", {"changed_fields": ["food_name"]}, False),
        ("FOOD_REQUEST_UPDATED", {"changed_fields": []}, False),
        ("DONATION_CANCELLED", {"from_lifecycle": "EXPIRED"}, False),
        (
            "FOOD_REQUEST_EXPIRED",
            {"from_lifecycle": "OPEN", "reason_code": "OWNER_CANCELLED"},
            True,
        ),
        ("DONATION_EXPIRED", {"from_lifecycle": "OPEN"}, False),
    ],
)
def test_audit_contract_rejects_unapproved_metadata_and_actors(
    action, metadata, system
):
    with pytest.raises(ValidationError):
        SUPPLY_DEMAND_AUDIT.validate_python(
            {
                "action": action,
                "entity_id": str(uuid4()),
                "actor_user_id": None if system else str(uuid4()),
                "sanitized_metadata": {"organisation_id": str(uuid4())} | metadata,
            }
        )


def migration_config(*arguments: str) -> Config:
    return Config(
        str(Path(__file__).resolve().parents[1] / "alembic.ini"),
        output_buffer=StringIO(),
        cmd_opts=SimpleNamespace(x=list(arguments)),
    )


def test_offline_upgrade_renders_only_supply_demand_tables():
    config = migration_config()
    assert ScriptDirectory.from_config(config).get_current_head() == "0011"
    command.upgrade(config, "0004:0005", sql=True)
    ddl = config.output_buffer.getvalue()
    assert ddl.count("CREATE TABLE") == 3
    assert all(
        f"CREATE TABLE {name} (" in ddl
        for name in (
            "donations",
            "food_safety_records",
            "food_requests",
        )
    )
    assert ddl.count("JSON_SCHEMA_VALID(") == 4
    assert "uq_food_requests_open_slot" in ddl
    assert "VIRTUAL" in ddl
    assert "ALTER TABLE" not in ddl
    # Check full expressions, including the independently frozen JSON schemas.
    flattened = sub(r"\s+", "", ddl)
    for model in (Donation, FoodSafetyRecord, FoodRequest):
        for check in model.__table__.constraints:
            if isinstance(check, CheckConstraint) and check.name not in {
                "ck_donations_listing_kind",
                "ck_donations_pickup_snapshot",
                "ck_donations_content_mode",
            }:
                expected = f"CONSTRAINT {check.name} CHECK ({check.sqltext})"
                assert sub(r"\s+", "", expected) in flattened


def test_whole_donation_migration_keeps_rows_and_adds_an_exclusive_slot():
    config = migration_config()
    command.upgrade(config, "0010:0011", sql=True)
    ddl = config.output_buffer.getvalue()
    assert "ADD COLUMN food_items JSON NULL" in ddl
    assert "UNIQUE (donation_id, whole_slot)" in ddl
    assert "servings IS NULL AND status IN ('ACTIVE', 'COMPLETED')" in ddl
    assert "DROP TABLE" not in ddl and "DELETE FROM" not in ddl


@pytest.mark.parametrize("arguments", [(), ("target=test", "disposable=yes")])
def test_revision_0005_refuses_offline_downgrade(arguments):
    config = migration_config(*arguments)
    with pytest.raises(SystemExit, match="requires online"):
        command.downgrade(config, "0005:0004", sql=True)
    assert "DROP TABLE" not in config.output_buffer.getvalue()


def test_revision_0005_refuses_online_development_downgrade(monkeypatch):
    script = ScriptDirectory.from_config(migration_config())
    module = script.get_revision("0005").module
    monkeypatch.setattr(module.context, "is_offline_mode", lambda: False)
    monkeypatch.setattr(
        module.context,
        "get_x_argument",
        lambda *, as_dictionary: {"target": "app", "disposable": "yes"},
    )
    with pytest.raises(SystemExit, match="requires online"):
        module.downgrade()


def test_revision_0006_offline_upgrade_only_changes_preparation_nullability():
    config = migration_config()
    script = ScriptDirectory.from_config(config)
    assert script.get_revision("0006").down_revision == "0005"
    command.upgrade(config, "0005:0006", sql=True)
    ddl = config.output_buffer.getvalue()
    assert ddl.count("ALTER TABLE") == 1
    assert "ALTER TABLE donations MODIFY COLUMN preparation_at DATETIME(6) NULL" in ddl
    assert "DROP" not in ddl


@pytest.mark.parametrize("arguments", [(), ("target=test", "disposable=yes")])
def test_revision_0006_refuses_offline_downgrade(arguments):
    config = migration_config(*arguments)
    with pytest.raises(SystemExit, match="requires online"):
        command.downgrade(config, "0006:0005", sql=True)
    assert "ALTER TABLE" not in config.output_buffer.getvalue()


def test_revision_0008_renders_additive_reservation_schema():
    config = migration_config("target=test")
    command.upgrade(config, "0007:0008", sql=True)
    ddl = config.output_buffer.getvalue()
    assert ddl.count("CREATE TABLE") == 1 and "CREATE TABLE reservations" in ddl
    assert "ADD COLUMN pickup_snapshot JSON NULL" in ddl
    assert "ck_donations_pickup_snapshot" in ddl
    assert "UNIQUE (donation_id, recipient_org_id, active_slot)" in ddl
    assert "KEY ix_reservations_expiry (status, expires_at, id)" in ddl
    assert "DROP" not in ddl and "UPDATE donations" not in ddl
    with pytest.raises(SystemExit, match="requires online"):
        command.downgrade(
            migration_config("target=test", "disposable=yes"), "0008:0007", sql=True
        )
