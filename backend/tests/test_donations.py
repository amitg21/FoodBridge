from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from json import dumps
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect
from sqlalchemy.orm import make_transient_to_detached

from app.core.auth_security import AuthError
from app.core.config import DemoSettings
from app.main import app
from app.models import Donation, FoodSafetyRecord
from app.schemas.donations import (
    CancelDonation,
    DonationFilters,
    DonationPatch,
    SyntheticDonationCreate,
)
from app.schemas.supply_demand import DonationCreate
from app.services.donations import (
    create_values,
    edit_values,
    request_digest,
    require_editable,
    require_publication_window,
    stamp_update,
)

NOW = datetime(2035, 1, 1, 12, 0, 0, 123456, tzinfo=UTC)
PATH = "/api/v1/donations"


@pytest.fixture
def creation():
    return DonationCreate(
        location_id=uuid4(),
        food_name="Synthetic meal",
        category="COOKED_VEG",
        total_servings=10,
        preparation_at=NOW,
        collection_deadline=NOW + timedelta(hours=1),
        safety={
            "storage_requirement": "HOT_CONTROLLED",
            "handling_declaration": "Synthetic note",
            "allergen_codes": ["MILK", "EGG"],
            "allergens_known": True,
            "attested": True,
        },
    )


@pytest.fixture
def rows(creation):
    values, safety = create_values(creation)
    return (
        Donation(**values, lifecycle="OPEN", reserved_servings=0, completed_servings=0),
        FoodSafetyRecord(**safety),
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"food_name": None},
        {"location_id": "bad"},
        {"total_servings": True},
        {"total_servings": "12"},
        {"total_servings": 3.0},
        {"category": "cooked_veg"},
        {"food_name": "   "},
        {"preparation_at": "2035-01-01T12:00:00"},
        {"collection_deadline": "2035-01-01T12:00:00.0000001Z"},
        {"donor_org_id": str(uuid4())},
        {"id": str(uuid4())},
        {"lifecycle": "CANCELLED"},
        {"reserved_servings": 0},
        {"completed_servings": 0},
        {"updated_at": NOW},
        {"safety": None},
        {"safety": {}},
        {"safety": {"attested": True}},
        {"safety": {"attested": True, "allergen_codes": ["EGG", "EGG"]}},
        {"safety": {"attested": True, "allergens_known": None}},
        {"safety": {"storage_requirement": "AMBIENT"}},
        {"safety": {"attested": "true", "storage_requirement": "AMBIENT"}},
        {"safety": {"attested": False, "storage_requirement": "AMBIENT"}},
        {"safety": {"attested": True, "donor_attested_at": NOW}},
    ],
)
def test_patch_rejects_unsupported_fields_and_values(payload):
    with pytest.raises(ValidationError):
        DonationPatch.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"limit": "0"},
        {"limit": "101"},
        {"limit": "1.0"},
        {"limit": "1e1"},
        {"offset": "10001"},
        {"offset": "-1"},
        {"lifecycle": "open"},
        {"category": "OTHER"},
        {"view": "completed"},
        {"donor_org_id": str(uuid4())},
    ],
)
def test_list_filters_are_bounded_and_scoped(payload):
    with pytest.raises(ValidationError):
        DonationFilters.model_validate(payload)


def test_filter_defaults_and_cancel_contract():
    filters = DonationFilters()
    assert filters.view is None
    assert DonationFilters.model_validate({"view": "active"}).view == "active"
    assert DonationFilters.model_validate({"view": "history"}).view == "history"
    assert (filters.limit, filters.offset, filters.lifecycle, filters.category) == (
        20,
        0,
        None,
        None,
    )
    assert (
        DonationFilters.model_validate({"limit": "100", "offset": "10000"}).offset
        == 10000
    )
    assert CancelDonation.model_validate({}).model_dump() == {}
    for payload in (None, [], {"reason": "Synthetic note"}):
        with pytest.raises(ValidationError):
            CancelDonation.model_validate(payload)


def test_normal_entry_point_exposes_legacy_and_showcase_operations():
    paths = {
        path: set(value)
        for path, value in app.openapi()["paths"].items()
        if path.startswith(PATH)
    }
    assert paths == {
        PATH: {"get", "post"},
        f"{PATH}/{{donation_id}}": {"get", "patch"},
        f"{PATH}/{{donation_id}}/cancel": {"post"},
        f"{PATH}/{{donation_id}}/reservations": {"get"},
        f"{PATH}/{{donation_id}}/reservations/{{pickup_id}}": {"get"},
        f"{PATH}/synthetic": {"post"},
        f"{PATH}/discovery": {"get"},
        f"{PATH}/discovery/{{donation_id}}": {"get"},
    }


def test_publication_and_current_deadline_boundaries(creation, rows):
    donation, _ = rows
    require_publication_window(creation, NOW)
    for invalid in (NOW - timedelta(microseconds=1), creation.collection_deadline):
        with pytest.raises(AuthError) as caught:
            require_publication_window(creation, invalid)
        assert caught.value.code == "INVALID_INPUT"
    with pytest.raises(AuthError) as caught:
        require_editable(donation, creation.collection_deadline.replace(tzinfo=None))
    assert caught.value.code == "DONATION_STATE_CONFLICT"


def test_timestamp_assignment_is_explicit_even_at_an_equal_clock_tick():
    tick = NOW.replace(tzinfo=None)
    row = Donation(id=str(uuid4()), updated_at=tick)
    make_transient_to_detached(row)
    row.updated_at = tick
    assert not inspect(row).attrs.updated_at.history.has_changes()
    stamp_update(row, tick)
    assert inspect(row).attrs.updated_at.history.added == [tick]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("food_name", "Other synthetic meal"),
        ("category", "PACKAGED_FOOD"),
        ("preparation_at", NOW - timedelta(hours=1)),
        ("collection_deadline", NOW + timedelta(hours=2)),
    ],
)
def test_substantive_food_changes_require_new_attestation(rows, field, value):
    now = NOW.replace(tzinfo=None)
    with pytest.raises(AuthError) as caught:
        edit_values(*rows, DonationPatch.model_validate({field: value}), now)
    assert caught.value.code == "INVALID_INPUT"
    changes, declaration_changes, attestation = edit_values(
        *rows,
        DonationPatch.model_validate({field: value, "safety": {"attested": True}}),
        now,
    )
    assert set(changes) == {field}
    assert declaration_changes == {}
    assert attestation is True


def test_quantity_location_and_equivalent_declarations_do_not_refresh_attestation(rows):
    now = NOW.replace(tzinfo=None)
    location_id = uuid4()
    patch = DonationPatch(location_id=location_id, total_servings=11)
    assert edit_values(*rows, patch, now) == (
        {"location_id": str(location_id), "total_servings": 11},
        {},
        False,
    )
    patch = DonationPatch(safety={"attested": True, "allergen_codes": ["MILK", "EGG"]})
    assert edit_values(*rows, patch, now) == ({}, {}, False)
    patch = DonationPatch(total_servings=11, safety={"attested": True})
    with pytest.raises(AuthError):
        edit_values(*rows, patch, now)


def test_merge_validates_complete_declaration_and_timestamps(rows):
    now = NOW.replace(tzinfo=None)
    for patch in (
        DonationPatch(safety={"attested": True, "allergens_known": False}),
        DonationPatch(collection_deadline=NOW, safety={"attested": True}),
    ):
        with pytest.raises(AuthError) as caught:
            edit_values(*rows, patch, now)
        assert caught.value.code == "INVALID_INPUT"
    patch = DonationPatch(
        safety={"attested": True, "allergens_known": False, "allergen_codes": []}
    )
    assert edit_values(*rows, patch, now) == (
        {},
        {"allergen_codes": [], "allergens_known": False},
        True,
    )


def test_normalized_digest_ignores_equivalent_array_order_and_utc_offset(creation):
    values = creation.model_dump(mode="json")
    values["preparation_at"] = creation.preparation_at.astimezone(
        timezone(timedelta(hours=5, minutes=30))
    ).isoformat()
    values["safety"]["allergen_codes"].reverse()
    equivalent = DonationCreate.model_validate(values)
    org_id = str(uuid4())
    assert request_digest(org_id, equivalent) == request_digest(org_id, creation)
    assert request_digest(str(uuid4()), equivalent) != request_digest(org_id, creation)
    assert request_digest(org_id, "first") != request_digest(org_id, "second")


def test_showcase_requires_explicit_mode_and_bounded_items(creation, monkeypatch):
    monkeypatch.delenv("FOODBRIDGE_DEMO_MODE", raising=False)
    assert DemoSettings(_env_file=None).demo_mode is False
    items = [{"name": "Fictional stew", "category": "COOKED_VEG"}, {"name": "Bread"}]
    payload = {
        "items": items,
        "location_id": creation.location_id,
        "collection_deadline": creation.collection_deadline,
    }
    synthetic = SyntheticDonationCreate.model_validate(payload)
    assert [item.name for item in synthetic.items] == ["Fictional stew", "Bread"]
    with pytest.raises(ValidationError):
        DonationCreate.model_validate(payload)
    for extra in (
        {"safety": None},
        {"preparation_at": None},
        {"listing_kind": "SYNTHETIC"},
        {"total_servings": 10},
        {"items": []},
        {"items": items * 11},
        {"items": [{"name": "   "}]},
        {"items": [{"name": "Bread", "servings": 3}]},
    ):
        with pytest.raises(ValidationError):
            SyntheticDonationCreate.model_validate(payload | extra)
    org_id = str(uuid4())
    assert request_digest(org_id, synthetic) != request_digest(org_id, creation)


def test_legacy_known_preparation_fingerprint_and_unknown_create_contract(creation):
    org_id = str(uuid4())
    payload = creation.model_dump(mode="json")
    payload["safety"]["allergen_codes"] = ["EGG", "MILK"]
    legacy = dumps(
        {"organisation_id": org_id, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
    )
    assert request_digest(org_id, creation) == sha256(legacy.encode("utf-8")).digest()

    omitted = DonationCreate.model_validate(
        {name: value for name, value in payload.items() if name != "preparation_at"}
    )
    explicit = DonationCreate.model_validate(payload | {"preparation_at": None})
    assert omitted.preparation_at is explicit.preparation_at is None
    assert request_digest(org_id, omitted) == request_digest(org_id, explicit)
    assert request_digest(org_id, omitted) != request_digest(org_id, creation)
    require_publication_window(omitted, NOW)
    with pytest.raises(AuthError):
        require_publication_window(omitted, omitted.collection_deadline)


def test_clearing_and_restoring_preparation_requires_fresh_attestation(rows):
    donation, declaration = rows
    now = NOW.replace(tzinfo=None)
    assert edit_values(*rows, DonationPatch(total_servings=11), now) == (
        {"total_servings": 11},
        {},
        False,
    )
    for old, new in ((now, None), (None, NOW)):
        donation.preparation_at = old
        with pytest.raises(AuthError):
            edit_values(*rows, DonationPatch(preparation_at=new), now)
        changes, declaration_changes, attestation = edit_values(
            donation,
            declaration,
            DonationPatch(preparation_at=new, safety={"attested": True}),
            now,
        )
        assert changes == {"preparation_at": None if new is None else now}
        assert declaration_changes == {}
        assert attestation is True
    donation.preparation_at = None
    assert edit_values(*rows, DonationPatch(preparation_at=None), now) == (
        {},
        {},
        False,
    )
