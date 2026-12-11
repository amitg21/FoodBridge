from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects import mysql

from app.cli import showcase_geography_migration
from app.main import app
from app.models import GeoArea, GeoCity, GeoFixtureSite, Location
from app.schemas.donations import DiscoveryFilters
from app.schemas.geography import GeographyFilters
from app.schemas.organisations import VerificationSubmission
from app.services.geography_discovery import (
    distance_km,
    geography_columns,
    geography_view,
)
from app.services.geography_places import assign_fixture, matches_fixture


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


def test_discovery_context_and_minimum_are_exposed_on_both_routes():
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
            "min_available_servings",
        } <= query.keys()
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
