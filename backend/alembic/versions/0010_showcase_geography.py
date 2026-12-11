"""Add the synthetic geography catalog, owned primary places and frozen destinations."""

from sqlalchemy import inspect

from alembic import context, op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "geo_cities",
    "geo_areas",
    "geo_fixture_sites",
    "organisation_primary_locations",
    "pickup_geo_snapshots",
)


def upgrade() -> None:
    if not context.is_offline_mode():
        inspector = inspect(op.get_bind())
        location_fields = {
            column["name"] for column in inspector.get_columns("locations")
        }
        if location_fields.intersection(
            {"geo_fixture_site_id", "publish_coarse_area"}
        ) or any(inspector.has_table(name) for name in NEW_TABLES):
            raise SystemExit(
                "Unexpected geography schema. Review partial revision 0010 before retrying."
            )

    op.execute("""
        CREATE TABLE geo_cities (
            id VARCHAR(40) COLLATE utf8mb4_0900_bin NOT NULL,
            label VARCHAR(120) NOT NULL,
            region VARCHAR(120) NOT NULL,
            latitude DECIMAL(9,6) NOT NULL,
            longitude DECIMAL(9,6) NOT NULL,
            CONSTRAINT pk_geo_cities PRIMARY KEY (id)
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE geo_areas (
            id VARCHAR(40) COLLATE utf8mb4_0900_bin NOT NULL,
            city_id VARCHAR(40) COLLATE utf8mb4_0900_bin NOT NULL,
            label VARCHAR(120) NOT NULL,
            latitude DECIMAL(9,6) NOT NULL,
            longitude DECIMAL(9,6) NOT NULL,
            CONSTRAINT pk_geo_areas PRIMARY KEY (id),
            KEY ix_geo_areas_city (city_id, id),
            CONSTRAINT fk_geo_areas_city FOREIGN KEY (city_id) REFERENCES geo_cities (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE geo_fixture_sites (
            id VARCHAR(40) COLLATE utf8mb4_0900_bin NOT NULL,
            area_id VARCHAR(40) COLLATE utf8mb4_0900_bin NOT NULL,
            label VARCHAR(120) NOT NULL,
            address_private VARCHAR(255) NOT NULL,
            latitude DECIMAL(9,6) NOT NULL,
            longitude DECIMAL(9,6) NOT NULL,
            guidance VARCHAR(255) NOT NULL,
            allow_handoff TINYINT(1) NOT NULL,
            CONSTRAINT pk_geo_fixture_sites PRIMARY KEY (id),
            KEY ix_geo_fixture_sites_area (area_id, id),
            CONSTRAINT ck_geo_sites_handoff CHECK (allow_handoff IN (0, 1)),
            CONSTRAINT fk_geo_sites_area FOREIGN KEY (area_id) REFERENCES geo_areas (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        ALTER TABLE locations
            ADD COLUMN geo_fixture_site_id VARCHAR(40) COLLATE utf8mb4_0900_bin NULL,
            ADD COLUMN publish_coarse_area TINYINT(1) NOT NULL DEFAULT 0,
            ADD CONSTRAINT uq_locations_org_id UNIQUE (organisation_id, id),
            ADD KEY ix_locations_geo_site (geo_fixture_site_id, id),
            ADD CONSTRAINT ck_locations_publish_coarse CHECK (publish_coarse_area IN (0, 1)),
            ADD CONSTRAINT ck_locations_publish_mapped CHECK (publish_coarse_area = 0 OR geo_fixture_site_id IS NOT NULL),
            ADD CONSTRAINT fk_locations_geo_site FOREIGN KEY (geo_fixture_site_id) REFERENCES geo_fixture_sites (id) ON DELETE RESTRICT
        """)
    op.execute("""
        CREATE TABLE organisation_primary_locations (
            organisation_id CHAR(36) NOT NULL,
            location_id CHAR(36) NOT NULL,
            submitted_at DATETIME(6) NOT NULL,
            review_state VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL,
            review_version INT UNSIGNED NOT NULL,
            CONSTRAINT pk_organisation_primary_locations PRIMARY KEY (organisation_id),
            KEY ix_primary_location_owned (organisation_id, location_id),
            CONSTRAINT ck_primary_location_review_state CHECK (review_state IN ('SUBMITTED', 'APPROVED', 'REJECTED')),
            CONSTRAINT fk_primary_location_owned FOREIGN KEY (organisation_id, location_id)
                REFERENCES locations (organisation_id, id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE pickup_geo_snapshots (
            donation_id CHAR(36) NOT NULL,
            area_id VARCHAR(40) COLLATE utf8mb4_0900_bin NOT NULL,
            latitude DECIMAL(9,6) NOT NULL,
            longitude DECIMAL(9,6) NOT NULL,
            guidance VARCHAR(255) NOT NULL,
            allow_handoff TINYINT(1) NOT NULL,
            CONSTRAINT pk_pickup_geo_snapshots PRIMARY KEY (donation_id),
            KEY ix_pickup_geo_area (area_id, donation_id),
            CONSTRAINT ck_pickup_geo_handoff CHECK (allow_handoff IN (0, 1)),
            CONSTRAINT fk_pickup_geo_donation FOREIGN KEY (donation_id) REFERENCES donations (id) ON DELETE RESTRICT,
            CONSTRAINT fk_pickup_geo_area FOREIGN KEY (area_id) REFERENCES geo_areas (id) ON DELETE RESTRICT
        ) ENGINE=InnoDB
        """)
    op.execute("""
        INSERT INTO geo_cities (id, label, region, latitude, longitude) VALUES
            ('lake-city', 'Lake City', 'Synthetic showcase region', 23.250000, 77.400000),
            ('river-city', 'River City', 'Synthetic showcase region', 22.720000, 75.860000)
        """)
    op.execute("""
        INSERT INTO geo_areas (id, city_id, label, latitude, longitude) VALUES
            ('lake-west', 'lake-city', 'West Landing', 23.250000, 77.350000),
            ('lake-east', 'lake-city', 'East Market', 23.260000, 77.460000),
            ('lake-south', 'lake-city', 'South Gardens', 23.080000, 77.410000),
            ('river-north', 'river-city', 'North Square', 22.760000, 75.860000),
            ('river-south', 'river-city', 'South Crossing', 22.680000, 75.870000)
        """)
    op.execute("""
        INSERT INTO geo_fixture_sites
            (id, area_id, label, address_private, latitude, longitude, guidance, allow_handoff) VALUES
            ('lake-west-a', 'lake-west', 'Demo landing A', 'Fictional landing A, West Landing', 23.247530, 77.338590, 'Simulated handover at the marked landing.', 1),
            ('lake-west-b', 'lake-west', 'Demo landing B', 'Fictional landing B, West Landing', 23.246200, 77.352400, 'Simulated handover at the marked entrance.', 0),
            ('lake-east-a', 'lake-east', 'Demo market A', 'Fictional market A, East Market', 23.254200, 77.456800, 'Simulated handover at the marked entrance.', 0),
            ('lake-east-b', 'lake-east', 'Demo market B', 'Fictional market B, East Market', 23.266100, 77.463100, 'Simulated handover at the marked entrance.', 0),
            ('lake-south-a', 'lake-south', 'Demo garden A', 'Fictional garden A, South Gardens', 23.078200, 77.411800, 'Simulated handover at the marked entrance.', 0),
            ('lake-south-b', 'lake-south', 'Demo garden B', 'Fictional garden B, South Gardens', 23.082100, 77.415100, 'Simulated handover at the marked entrance.', 0),
            ('river-north-a', 'river-north', 'Demo square A', 'Fictional square A, North Square', 22.757200, 75.858800, 'Simulated handover at the marked entrance.', 0),
            ('river-north-b', 'river-north', 'Demo square B', 'Fictional square B, North Square', 22.762100, 75.863100, 'Simulated handover at the marked entrance.', 0),
            ('river-south-a', 'river-south', 'Demo crossing A', 'Fictional crossing A, South Crossing', 22.678200, 75.868800, 'Simulated handover at the marked entrance.', 0),
            ('river-south-b', 'river-south', 'Demo crossing B', 'Fictional crossing B, South Crossing', 22.682100, 75.873100, 'Simulated handover at the marked entrance.', 0)
        """)


def downgrade() -> None:
    args = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or args.get("target") != "test"
        or args.get("disposable") != "yes"
    ):
        raise SystemExit(
            "Revision 0010 downgrade requires online -x target=test -x disposable=yes."
        )
    connection = op.get_bind()
    if any(
        connection.exec_driver_sql(query).scalar()
        for query in (
            "SELECT 1 FROM pickup_geo_snapshots LIMIT 1",
            "SELECT 1 FROM organisation_primary_locations LIMIT 1",
            "SELECT 1 FROM locations WHERE geo_fixture_site_id IS NOT NULL LIMIT 1",
        )
    ):
        raise SystemExit(
            "Revision 0010 downgrade stopped because mapped places or pickups exist."
        )
    op.drop_table("pickup_geo_snapshots")
    op.drop_table("organisation_primary_locations")
    op.execute("""
        ALTER TABLE locations
            DROP FOREIGN KEY fk_locations_geo_site,
            DROP CHECK ck_locations_publish_mapped,
            DROP CHECK ck_locations_publish_coarse,
            DROP INDEX ix_locations_geo_site,
            DROP INDEX uq_locations_org_id,
            DROP COLUMN publish_coarse_area,
            DROP COLUMN geo_fixture_site_id
        """)
    op.drop_table("geo_fixture_sites")
    op.drop_table("geo_areas")
    op.drop_table("geo_cities")
