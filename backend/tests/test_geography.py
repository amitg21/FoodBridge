from decimal import Decimal
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, literal, select
from sqlalchemy.dialects import mysql

from app.cli import showcase_geography_migration
from app.core.auth_security import AuthError
from app.main import app
from app.models import GeoArea, GeoCity, GeoFixtureSite, Location
from app.schemas.donations import DiscoveryFilters
from app.schemas.geography import (
    FixtureAssignment,
    GeographyFilters,
    PinAssignment,
    RealPinAssignment,
)
from app.schemas.organisations import VerificationSubmission
from app.services.geography_discovery import (
    distance_km,
    geography_columns,
    geography_view,
    real_geography,
)
from app.services.geography_places import (
    assign_fixture,
    fixture_for,
    location_assignment,
    matches_fixture,
    real_marker,
    resolve_location,
)
from app.services.place_search import decode_places


@pytest.mark.parametrize("value", ["", "   ", "replace-me"])
def test_migration_prompt_rejects_empty_or_placeholder_input(monkeypatch, value):
    monkeypatch.setattr(
        showcase_geography_migration, "getpass", Mock(return_value=value)
    )
    with pytest.raises(SystemExit, match="foodbridge_migrate"):
        showcase_geography_migration.migration_settings()


def test_migration_prompt_uses_the_dedicated_account_and_preserves_password(
    monkeypatch,
):
    prompt = Mock(return_value=" synthetic test input ")
    monkeypatch.setattr(showcase_geography_migration, "getpass", prompt)
    settings = showcase_geography_migration.migration_settings()
    prompt.assert_called_once_with(
        "MySQL password for foodbridge_migrate: ", echo_char="*"
    )
    assert (settings.host, settings.port, settings.name, settings.user) == (
        "127.0.0.1",
        3306,
        "foodbridge_dev",
        "foodbridge_migrate",
    )
    assert settings.password.get_secret_value() == " synthetic test input "


@pytest.mark.parametrize(
    "inputs",
    [
        {},
        {"city_id": "Lake City"},
        {"city_id": "lake-city", "mode": "same_city", "radius_km": 10},
        {"city_id": "lake-city", "radius_km": 15},
        {"city_id": "lake-city", "origin": "area"},
        {"city_id": "lake-city", "origin_area_id": "lake-west"},
    ],
)
def test_scope_rejects_missing_ambiguous_and_unsupported_filters(inputs):
    with pytest.raises(ValidationError):
        GeographyFilters.model_validate(inputs)


def test_discovery_context_and_category_are_exposed_on_both_routes():
    schema = app.openapi()["paths"]
    for path in (
        "/api/v1/donations/discovery",
        "/api/v1/donations/discovery/{donation_id}",
    ):
        query = {
            item["name"]: item["required"]
            for item in schema[path]["get"]["parameters"]
            if item["in"] == "query"
        }
        assert query["city_id"] is True
        assert {
            "mode",
            "origin",
            "origin_area_id",
            "radius_km",
            "category",
        } <= query.keys()
        assert "min_available_servings" not in query
    with pytest.raises(ValidationError):
        DiscoveryFilters(city_id="lake-city", min_available_servings=0)


def test_geographic_projection_uses_anchor_and_distance_band_only():
    row = {
        "city_id": "lake-city",
        "area_id": "lake-west",
        "area_label": "West Landing",
        "marker_latitude": 23.25,
        "marker_longitude": 77.35,
        "distance_km": 5,
        "address_private": "Synthetic private entrance",
        "destination": "never copied",
    }
    assert geography_view(row).model_dump() == {
        "city_id": "lake-city",
        "area_id": "lake-west",
        "area_label": "West Landing",
        "marker": {"latitude": 23.25, "longitude": 77.35},
        "distance_band": "0–5 km",
    }
    assert geography_view(row | {"distance_km": 5.000001}).distance_band == "5–10 km"


def test_mysql_distance_projection_uses_supported_functions_and_coarse_fields():
    origin = GeoCity(id="lake-city", latitude=23.25, longitude=77.4)
    distance = distance_km(origin)
    sql = str(
        select(*geography_columns(distance))
        .where(GeoArea.city_id == "lake-city", distance <= 10)
        .compile(dialect=mysql.dialect())
    ).lower()
    assert all(
        token in sql
        for token in ("round(", "least(", "greatest(", "asin(", "geo_areas.latitude")
    )
    assert "geo_fixture_sites" not in sql


def test_owned_mapping_only_matches_canonical_values():
    site = GeoFixtureSite(
        id="lake-west-a",
        address_private="Fictional landing",
        latitude=23.25,
        longitude=77.35,
    )
    location = Location()
    assign_fixture(location, site)
    assert matches_fixture(location, site)
    location.address_private = "Another fictional address"
    assert not matches_fixture(location, site)


def test_free_pin_is_area_validated_and_scoped_to_its_owner():
    area = GeoArea(
        id="lake-west",
        city_id="lake-city",
        latitude=Decimal("23.25"),
        longitude=Decimal("77.35"),
    )
    session = Mock()
    saved = {}
    session.get.side_effect = lambda model, identifier: (
        area if model is GeoArea and identifier == area.id else saved.get(identifier)
    )
    session.add.side_effect = lambda site: saved.update({site.id: site})
    pin = PinAssignment(
        city_id=area.city_id,
        area_id=area.id,
        source="demo",
        latitude=Decimal("23.251234"),
        longitude=Decimal("77.35"),
    )
    first = resolve_location(session, "donor-a", pin)
    assert resolve_location(session, "donor-a", pin) is first
    assert resolve_location(session, "donor-b", pin).id != first.id
    assert location_assignment(area, first) == pin
    assert not first.allow_handoff
    beyond_demo = pin.model_copy(update={"latitude": Decimal("28.6")})
    with pytest.raises(AuthError):
        resolve_location(session, "donor-a", beyond_demo)
    real = beyond_demo.model_copy(update={"source": "real"})
    assert location_assignment(area, resolve_location(session, "donor-a", real)) == real
    with pytest.raises(AuthError):
        resolve_location(
            session, "donor-a", pin.model_copy(update={"city_id": "other-city"})
        )
    with pytest.raises(AuthError):
        fixture_for(
            session,
            FixtureAssignment(city_id=area.city_id, area_id=area.id, site_id=first.id),
        )


def test_place_search_projects_public_names_and_valid_coordinates_only():
    place = {
        "properties": {
            "name": "Example City",
            "city": "Example City",
            "country": "Example Country",
            "street": "Hidden field",
        },
        "geometry": {"type": "Point", "coordinates": [77.3, 23.2]},
    }
    invalid = place | {"geometry": {"type": "Point", "coordinates": [85, 92]}}
    assert [
        row.model_dump() for row in decode_places({"features": [invalid, place]})
    ] == [
        {
            "label": "Example City, Example Country",
            "point": {"latitude": 23.2, "longitude": 77.3},
        }
    ]
    with pytest.raises(ValueError):
        decode_places({"unexpected": "payload"})


def test_real_discovery_uses_the_same_coarse_grid_for_filtering_and_markers():
    pin = RealPinAssignment(
        source="real", latitude=Decimal("23.256123"), longitude=Decimal("77.412345")
    )
    origin = real_marker(pin.latitude, pin.longitude)
    assert origin.latitude == pytest.approx(23.25)
    assert origin.longitude == pytest.approx(77.41)
    assert GeographyFilters(city_id="real", radius_km=5).origin == "auto"
    with pytest.raises(ValidationError):
        GeographyFilters(city_id="real", mode="same_city")
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def add_functions(connection, _):
        connection.create_function("least", -1, min)
        connection.create_function("greatest", -1, max)

    try:
        with engine.connect() as connection:
            for longitude, within_radius in ((77.438761, True), (77.810111, False)):
                distance, columns = real_geography(
                    origin, literal(23.257111), literal(longitude)
                )
                row = (
                    connection.execute(
                        select(*columns, (distance <= 5).label("nearby"))
                    )
                    .mappings()
                    .one()
                )
                assert bool(row["nearby"]) == within_radius
                view = geography_view(row)
                assert view.city_id == "real"
                assert view.area_id.startswith("real-")
                assert view.marker.longitude != longitude
                assert view.marker.latitude == pytest.approx(origin.latitude)
    finally:
        engine.dispose()


def test_submission_requires_exactly_one_owned_or_new_location():
    payload = {
        "fixture": {
            "city_id": "lake-city",
            "area_id": "lake-west",
            "site_id": "lake-west-a",
        },
        "expected_verification_version": 0,
    }
    for selection in (
        {},
        {
            "label": "Synthetic place",
            "location_id": "8f2ba818-e916-45cc-8cbb-9f10c34cf1e3",
        },
    ):
        with pytest.raises(ValidationError):
            VerificationSubmission.model_validate(payload | selection)
    assert (
        VerificationSubmission.model_validate(
            payload | {"label": "Synthetic place"}
        ).label
        == "Synthetic place"
    )
