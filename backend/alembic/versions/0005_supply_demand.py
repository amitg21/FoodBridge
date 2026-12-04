"""Create donation, donor declaration and recipient request tables."""

from sqlalchemy import inspect

from alembic import context, op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TABLES = ("donations", "food_safety_records", "food_requests")


def upgrade() -> None:
    if not context.is_offline_mode():
        existing = set(inspect(op.get_bind()).get_table_names()).intersection(TABLES)
        if existing:
            raise SystemExit(
                "Revision 0005 found existing supply/demand tables. "
                "Review the partial MySQL DDL recovery procedure before retrying."
            )

    # Keep vocabulary literals fixed here and indexes inline with CREATE TABLE.
    op.execute("""
        CREATE TABLE donations (
            id CHAR(36) NOT NULL,
            donor_org_id CHAR(36) NOT NULL,
            location_id CHAR(36) NOT NULL,
            food_name VARCHAR(160) NOT NULL,
            category VARCHAR(24) COLLATE utf8mb4_0900_bin NOT NULL,
            total_servings INT NOT NULL,
            reserved_servings INT NOT NULL DEFAULT 0,
            completed_servings INT NOT NULL DEFAULT 0,
            preparation_at DATETIME(6) NOT NULL,
            collection_deadline DATETIME(6) NOT NULL,
            lifecycle VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL DEFAULT 'OPEN',
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_donations PRIMARY KEY (id),
            KEY ix_donations_donor_org_id (donor_org_id),
            KEY ix_donations_location_id (location_id),
            KEY ix_donations_lifecycle_deadline (lifecycle, collection_deadline),
            CONSTRAINT fk_donations_donor_org FOREIGN KEY (donor_org_id)
                REFERENCES organisations (id) ON DELETE RESTRICT,
            CONSTRAINT fk_donations_location FOREIGN KEY (location_id)
                REFERENCES locations (id) ON DELETE RESTRICT,
            CONSTRAINT ck_donations_total_servings CHECK (total_servings > 0),
            CONSTRAINT ck_donations_serving_counters CHECK (
                reserved_servings >= 0 AND completed_servings >= 0
                AND reserved_servings + completed_servings <= total_servings
            ),
            CONSTRAINT ck_donations_time_window CHECK (preparation_at < collection_deadline),
            CONSTRAINT ck_donations_lifecycle CHECK (
                lifecycle IN ('OPEN', 'CLOSED', 'EXPIRED', 'CANCELLED')
            ),
            CONSTRAINT ck_donations_category CHECK (
                category IN ('COOKED_VEG', 'COOKED_NON_VEG', 'BAKED_GOODS',
                             'FRESH_PRODUCE', 'PACKAGED_FOOD')
            ),
            CONSTRAINT ck_donations_food_name CHECK (CHAR_LENGTH(TRIM(food_name)) > 0)
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE food_safety_records (
            id CHAR(36) NOT NULL,
            donation_id CHAR(36) NOT NULL,
            storage_requirement VARCHAR(16) COLLATE utf8mb4_0900_bin NOT NULL,
            handling_declaration VARCHAR(500) NOT NULL,
            allergen_codes JSON NOT NULL,
            allergens_known TINYINT(1) NOT NULL,
            donor_attested_at DATETIME(6) NOT NULL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_food_safety_records PRIMARY KEY (id),
            CONSTRAINT uq_food_safety_records_donation_id UNIQUE (donation_id),
            CONSTRAINT fk_food_safety_records_donation FOREIGN KEY (donation_id)
                REFERENCES donations (id) ON DELETE RESTRICT,
            CONSTRAINT ck_food_safety_records_storage_requirement CHECK (
                storage_requirement IN ('AMBIENT', 'HOT_CONTROLLED', 'CHILLED', 'FROZEN')
            ),
            CONSTRAINT ck_food_safety_records_handling_declaration CHECK (
                CHAR_LENGTH(TRIM(handling_declaration)) > 0
            ),
            CONSTRAINT ck_food_safety_records_allergens_known CHECK (allergens_known IN (0, 1)),
            CONSTRAINT ck_food_safety_records_allergen_codes CHECK (
                JSON_SCHEMA_VALID(
                    '{"type": "array", "items": {"type": "string", "enum": ["CELERY", "CRUSTACEANS", "EGG", "FISH", "GLUTEN_CEREALS", "LUPIN", "MILK", "MOLLUSCS", "MUSTARD", "PEANUT", "SESAME", "SOY", "SULPHITES", "TREE_NUTS"]}, "minItems": 0, "maxItems": 14, "uniqueItems": true}',
                    allergen_codes
                )
            ),
            CONSTRAINT ck_food_safety_records_unknown_allergens CHECK (
                allergens_known = 1 OR JSON_LENGTH(allergen_codes) = 0
            )
        ) ENGINE=InnoDB
        """)
    op.execute("""
        CREATE TABLE food_requests (
            id CHAR(36) NOT NULL,
            recipient_org_id CHAR(36) NOT NULL,
            location_id CHAR(36) NOT NULL,
            requested_servings INT NOT NULL,
            capacity_servings INT NOT NULL,
            reserved_servings INT NOT NULL DEFAULT 0,
            completed_servings INT NOT NULL DEFAULT 0,
            urgency VARCHAR(6) COLLATE utf8mb4_0900_bin NOT NULL,
            accepted_categories JSON NOT NULL,
            supported_storage JSON NOT NULL,
            excluded_allergens JSON NOT NULL,
            availability_start DATETIME(6) NOT NULL,
            availability_end DATETIME(6) NOT NULL,
            max_distance_km DECIMAL(8,3) NOT NULL,
            lifecycle VARCHAR(9) COLLATE utf8mb4_0900_bin NOT NULL DEFAULT 'OPEN',
            open_slot TINYINT GENERATED ALWAYS AS (
                CASE WHEN lifecycle = 'OPEN' THEN 1 ELSE NULL END
            ) VIRTUAL,
            created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            updated_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
            CONSTRAINT pk_food_requests PRIMARY KEY (id),
            CONSTRAINT uq_food_requests_open_slot UNIQUE (recipient_org_id, location_id, open_slot),
            KEY ix_food_requests_recipient_org_id (recipient_org_id),
            KEY ix_food_requests_location_id (location_id),
            KEY ix_food_requests_lifecycle_availability_end (lifecycle, availability_end),
            CONSTRAINT fk_food_requests_recipient_org FOREIGN KEY (recipient_org_id)
                REFERENCES organisations (id) ON DELETE RESTRICT,
            CONSTRAINT fk_food_requests_location FOREIGN KEY (location_id)
                REFERENCES locations (id) ON DELETE RESTRICT,
            CONSTRAINT ck_food_requests_serving_capacity CHECK (
                requested_servings > 0 AND capacity_servings > 0
                AND capacity_servings <= requested_servings
            ),
            CONSTRAINT ck_food_requests_serving_counters CHECK (
                reserved_servings >= 0 AND completed_servings >= 0
                AND reserved_servings + completed_servings <= capacity_servings
            ),
            CONSTRAINT ck_food_requests_time_window CHECK (availability_start < availability_end),
            CONSTRAINT ck_food_requests_max_distance CHECK (max_distance_km > 0),
            CONSTRAINT ck_food_requests_lifecycle CHECK (
                lifecycle IN ('OPEN', 'CLOSED', 'EXPIRED', 'CANCELLED')
            ),
            CONSTRAINT ck_food_requests_urgency CHECK (urgency IN ('LOW', 'MEDIUM', 'HIGH')),
            CONSTRAINT ck_food_requests_accepted_categories CHECK (
                JSON_SCHEMA_VALID(
                    '{"type": "array", "items": {"type": "string", "enum": ["COOKED_VEG", "COOKED_NON_VEG", "BAKED_GOODS", "FRESH_PRODUCE", "PACKAGED_FOOD"]}, "minItems": 1, "maxItems": 5, "uniqueItems": true}',
                    accepted_categories
                )
            ),
            CONSTRAINT ck_food_requests_supported_storage CHECK (
                JSON_SCHEMA_VALID(
                    '{"type": "array", "items": {"type": "string", "enum": ["AMBIENT", "HOT_CONTROLLED", "CHILLED", "FROZEN"]}, "minItems": 1, "maxItems": 4, "uniqueItems": true}',
                    supported_storage
                )
            ),
            CONSTRAINT ck_food_requests_excluded_allergens CHECK (
                JSON_SCHEMA_VALID(
                    '{"type": "array", "items": {"type": "string", "enum": ["CELERY", "CRUSTACEANS", "EGG", "FISH", "GLUTEN_CEREALS", "LUPIN", "MILK", "MOLLUSCS", "MUSTARD", "PEANUT", "SESAME", "SOY", "SULPHITES", "TREE_NUTS"]}, "minItems": 0, "maxItems": 14, "uniqueItems": true}',
                    excluded_allergens
                )
            )
        ) ENGINE=InnoDB
        """)


def downgrade() -> None:
    arguments = context.get_x_argument(as_dictionary=True)
    if (
        context.is_offline_mode()
        or arguments.get("target") != "test"
        or arguments.get("disposable") != "yes"
    ):
        raise SystemExit(
            "Revision 0005 downgrade requires online -x target=test -x disposable=yes."
        )
    for table in reversed(TABLES):
        op.drop_table(table)
