param([switch]$Apply)

$ErrorActionPreference = 'Stop'
$backend = Join-Path (Split-Path -Parent $PSScriptRoot) 'backend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'The FoodBridge backend virtual environment is missing.'
}

$source = @'
from datetime import datetime, timedelta
from decimal import Decimal
from json import loads
from sys import argv, stderr
from uuid import UUID

from sqlalchemy import inspect
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.core.config import load_test_database_settings
from app.core.database import Database

SCHEMA = "foodbridge_test"
ACCOUNT = "foodbridge_test@127.0.0.1"
MARKER = "alembic_version"
REVISION = "0005"

# Column names and foreign keys come from revisions 0002 through 0005.
COLUMNS = {
    MARKER: "version_num",
    "audit_logs": "id actor_user_id action entity_type entity_id sanitized_metadata created_at",
    "donations": "id donor_org_id location_id food_name category total_servings reserved_servings "
                 "completed_servings preparation_at collection_deadline lifecycle created_at updated_at",
    "food_requests": "id recipient_org_id location_id requested_servings capacity_servings reserved_servings "
                     "completed_servings urgency accepted_categories supported_storage excluded_allergens "
                     "availability_start availability_end max_distance_km lifecycle open_slot created_at updated_at",
    "food_safety_records": "id donation_id storage_requirement handling_declaration allergen_codes "
                           "allergens_known donor_attested_at created_at updated_at",
    "idempotency_keys": "id user_id operation key request_digest safe_result_reference expires_at created_at",
    "locations": "id organisation_id label address_private latitude longitude created_at updated_at",
    "organisation_members": "id user_id organisation_id membership_role created_at updated_at",
    "organisations": "id name type verification_status verified_by verified_at created_at updated_at verification_version",
    "refresh_sessions": "id user_id token_digest expires_at revoked_at rotated_from created_at updated_at",
    "users": "id email_normalized display_name password_hash role is_active created_at updated_at",
}
FOREIGN_KEYS = {
    "audit_logs": {("actor_user_id", "users")},
    "donations": {("donor_org_id", "organisations"), ("location_id", "locations")},
    "food_requests": {("recipient_org_id", "organisations"), ("location_id", "locations")},
    "food_safety_records": {("donation_id", "donations")},
    "idempotency_keys": {("user_id", "users")},
    "locations": {("organisation_id", "organisations")},
    "organisation_members": {("user_id", "users"), ("organisation_id", "organisations")},
    "organisations": {("verified_by", "users")},
    "refresh_sessions": {("user_id", "users"), ("rotated_from", "refresh_sessions")},
}
CHECKS = {
    "donations": "total_servings serving_counters time_window lifecycle category food_name",
    "food_requests": "serving_capacity serving_counters time_window max_distance lifecycle urgency "
                     "accepted_categories supported_storage excluded_allergens",
    "food_safety_records": "storage_requirement handling_declaration allergens_known allergen_codes unknown_allergens",
    "locations": "latitude longitude",
    "organisation_members": "role",
    "organisations": "type verification_status",
    "users": "role is_active",
}
INDEXES = {
    "audit_logs": "ix_audit_logs_actor_user_id",
    "donations": "ix_donations_donor_org_id ix_donations_location_id ix_donations_lifecycle_deadline",
    "food_requests": "uq_food_requests_open_slot ix_food_requests_recipient_org_id "
                     "ix_food_requests_location_id ix_food_requests_lifecycle_availability_end",
    "food_safety_records": "uq_food_safety_records_donation_id",
    "idempotency_keys": "uq_idempotency_keys_actor_operation_key ix_idempotency_keys_actor_operation_expiry",
    "locations": "ix_locations_organisation_id",
    "organisation_members": "uq_organisation_members_user_org ix_organisation_members_organisation_id",
    "organisations": "ix_organisations_verified_by",
    "refresh_sessions": "uq_refresh_sessions_token_digest uq_refresh_sessions_rotated_from ix_refresh_sessions_user_expires_at",
    "users": "uq_users_email_normalized",
}
NULLABLE = {
    "audit_logs": {"actor_user_id"}, "food_requests": {"open_slot"},
    "organisations": {"verified_by", "verified_at"}, "refresh_sessions": {"revoked_at", "rotated_from"},
}
DELETE_ORDER = (
    "food_safety_records", "donations", "idempotency_keys", "audit_logs",
    "refresh_sessions", "organisation_members", "locations", "organisations", "users",
)
COUNTS = {name: 1 for name in COLUMNS if name != MARKER}
COUNTS.update(food_requests=0, users=2)


class RecoveryStop(Exception):
    pass


def require(condition, message):
    if not condition:
        raise RecoveryStop(message)


def schema_definitions(connection):
    present = dict(connection.exec_driver_sql(
        "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()"
    ).all())
    require(present == dict.fromkeys(COLUMNS, "InnoDB"), "Unexpected tables or storage engine for revision 0005.")
    inspector = inspect(connection)
    definitions = {}
    for table, fields in COLUMNS.items():
        columns = {column["name"]: column for column in inspector.get_columns(table)}
        primary = "version_num" if table == MARKER else "id"
        require(set(columns) == set(fields.split()) and
                inspector.get_pk_constraint(table)["constrained_columns"] == [primary],
                f"Unexpected columns or primary key in {table}.")
        require(getattr(columns[primary]["type"], "length", None) == (32 if table == MARKER else 36),
                f"Unexpected primary key width in {table}.")
        require({name for name, column in columns.items() if column["nullable"]} == NULLABLE.get(table, set()),
                f"Unexpected column nullability in {table}.")
        require({check["name"] for check in inspector.get_check_constraints(table)} == {
            f"ck_{table}_{suffix}" for suffix in CHECKS.get(table, "").split()
        }, f"Unexpected CHECK constraints in {table}.")
        require({index["name"]: bool(index["unique"]) for index in inspector.get_indexes(table)} == {
            name: name.startswith("uq_") for name in INDEXES.get(table, "").split()
        }, f"Unexpected indexes in {table}.")
        keys = set()
        reflected_keys = inspector.get_foreign_keys(table)
        for key in reflected_keys:
            source = key["constrained_columns"]
            require(len(source) == 1 and key["referred_columns"] == ["id"] and
                    key["referred_schema"] in (None, SCHEMA) and
                    key.get("options", {}).get("ondelete", "RESTRICT") in ("RESTRICT", "NO ACTION"),
                    f"Unexpected foreign key in {table}.")
            keys.add((source[0], key["referred_table"]))
        require(len(reflected_keys) == len(keys) and keys == FOREIGN_KEYS.get(table, set()),
                f"Unexpected foreign key relationships in {table}.")
        definitions[table] = connection.exec_driver_sql(f"SHOW CREATE TABLE `{table}`").one()[1]
    return definitions


def locked_rows(connection, table, limit):
    primary = "version_num" if table == MARKER else "id"
    # The extra row makes a matching count scan to the end of the primary key range.
    return connection.exec_driver_sql(
        f"SELECT * FROM `{table}` FORCE INDEX (PRIMARY) ORDER BY `{primary}` LIMIT %s FOR UPDATE",
        (limit,),
    ).mappings().all()


def require_revision(connection):
    require([row["version_num"] for row in locked_rows(connection, MARKER, 2)] == [REVISION],
            "Expected exactly one Alembic marker at revision 0005.")


def identify_fixtures(rows):
    for table, expected in COUNTS.items():
        require(len(rows[table]) == expected, f"Unexpected residual row count in {table}.")
    ids = [row["id"] for entries in rows.values() for row in entries]
    require(len(set(ids)) == 10 and all(
        isinstance(value, str) and UUID(value).version == 4 and str(UUID(value)) == value for value in ids
    ), "Expected ten distinct fixture UUIDs.")
    for table, entries in rows.items():
        for row in entries:
            require(isinstance(row["created_at"], datetime) and
                    ("updated_at" not in row or row["updated_at"] == row["created_at"]),
                    f"Unexpected fixture timestamps in {table}.")

    def matches(table, row, **values):
        require(all(row[key] == expected for key, expected in values.items()),
                f"Residual row in {table} does not match the historical fixture.")

    users = {row["role"]: row for row in rows["users"]}
    require(set(users) == {"ADMIN", "DONOR"}, "Expected the migration donor and administrator fixtures.")
    for row in users.values():
        matches("users", row, email_normalized=f"{row['id']}@example.invalid",
                display_name="Synthetic migration actor", password_hash="fixture-only", is_active=1)
    donor_id, admin_id = users["DONOR"]["id"], users["ADMIN"]["id"]
    one = {table: entries[0] for table, entries in rows.items() if len(entries) == 1}
    org_id, location_id, audit_id, donation_id = (
        one[table]["id"] for table in ("organisations", "locations", "audit_logs", "donations")
    )
    decided = datetime(2026, 12, 3, 12, 0, 0, 123456)
    expires = datetime(2035, 1, 1)
    prepared = datetime(2035, 1, 1, 11, 30, 45, 123456)
    matches("organisations", one["organisations"], name="Synthetic migration organisation", type="DONOR",
            verification_status="VERIFIED", verification_version=3, verified_by=admin_id, verified_at=decided)
    matches("organisation_members", one["organisation_members"], user_id=donor_id,
            organisation_id=org_id, membership_role="OWNER")
    matches("locations", one["locations"], organisation_id=org_id, label="Synthetic migration location",
            address_private="Synthetic fixture", latitude=Decimal("0.000001"), longitude=Decimal("-0.000001"))
    matches("refresh_sessions", one["refresh_sessions"], user_id=donor_id, token_digest=bytes(range(32)),
            expires_at=expires, revoked_at=None, rotated_from=None)
    audit = one["audit_logs"]
    matches("audit_logs", audit, actor_user_id=admin_id, action="ORGANISATION_VERIFICATION",
            entity_type="organisation", entity_id=org_id, created_at=decided)
    audit_metadata = loads(audit["sanitized_metadata"])
    require(audit_metadata == {
        "from_status": "SUSPENDED", "to_status": "VERIFIED", "verification_version": 3, "reason": "REVIEW_COMPLETED",
    } and type(audit_metadata["verification_version"]) is int, "Unexpected audit metadata for the migration fixture.")
    matches("idempotency_keys", one["idempotency_keys"], user_id=admin_id, operation="organisation.verify",
            key=bytes(32), request_digest=bytes(reversed(range(32))), safe_result_reference=audit_id, expires_at=expires)
    matches("donations", one["donations"], donor_org_id=org_id, location_id=location_id,
            food_name="Synthetic migration donation", category="COOKED_VEG", total_servings=3,
            reserved_servings=0, completed_servings=0, preparation_at=prepared,
            collection_deadline=prepared + timedelta(hours=1), lifecycle="OPEN")
    declaration = one["food_safety_records"]
    matches("food_safety_records", declaration, donation_id=donation_id, storage_requirement="CHILLED",
            handling_declaration="Synthetic migration declaration", allergens_known=1, donor_attested_at=prepared)
    require(loads(declaration["allergen_codes"]) == [], "Unexpected food declaration allergen codes.")
    return {table: [row["id"] for row in rows[table]] for table in DELETE_ORDER}


def recover(connection, apply):
    target = connection.exec_driver_sql("SELECT DATABASE(), CURRENT_USER(), @@SESSION.foreign_key_checks").one()
    require(target == (SCHEMA, ACCOUNT, 1), "Expected the authenticated disposable account with foreign keys enabled.")
    before = schema_definitions(connection)
    require_revision(connection)
    rows = {table: locked_rows(connection, table, count + 1) for table, count in COUNTS.items()}
    fixtures = identify_fixtures(rows)
    require(schema_definitions(connection) == before, "The schema changed during inspection.")
    if not apply:
        return
    for table, ids in fixtures.items():
        for fixture_id in ids:
            result = connection.exec_driver_sql(f"DELETE FROM `{table}` WHERE `id` = %s", (fixture_id,))
            require(result.rowcount == 1, f"Expected to delete one identified row from {table}.")
    for table in COUNTS:
        require(not locked_rows(connection, table, 1), f"Expected {table} to be empty after cleanup.")
    require_revision(connection)
    require(connection.exec_driver_sql("SELECT @@SESSION.foreign_key_checks").scalar_one() == 1,
            "Foreign key checks must remain enabled.")
    require(schema_definitions(connection) == before, "The schema changed during cleanup.")


def main(apply):
    try:
        settings = load_test_database_settings()
    except (OSError, ValueError):
        raise RecoveryStop("Invalid disposable TEST_DB_* settings.") from None
    require((settings.host, settings.port, settings.name, settings.user) == ("127.0.0.1", 3306, SCHEMA, SCHEMA),
            "Expected the configured foodbridge_test account and schema on 127.0.0.1:3306.")
    database = Database(settings)
    try:
        with database.engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                recover(connection, apply)
    finally:
        database.engine.dispose()
    if apply:
        print("Recovery committed. Removed 10 fixture rows. Application tables are empty and revision 0005 is intact.")
    else:
        print("Preflight passed. Identified all 10 historical migration fixture rows. Re-run with -Apply to recover.")


if __name__ == "__main__":
    try:
        main(argv[1] == "apply")
    except RecoveryStop as error:
        print(f"STOP: {error}", file=stderr)
        raise SystemExit(1) from None
    except DBAPIError as error:
        code = error.orig.args[0] if error.orig.args and isinstance(error.orig.args[0], int) else "unknown"
        print(f"STOP: MySQL operation failed (error {code}). Inspect the disposable revision and row counts before retrying.", file=stderr)
        raise SystemExit(1) from None
    except (OSError, SQLAlchemyError, TypeError, ValueError):
        print("STOP: The recovery operation failed. Inspect the disposable revision and row counts before retrying.", file=stderr)
        raise SystemExit(1) from None
'@

$mode = if ($Apply) { 'apply' } else { 'check' }
Push-Location -LiteralPath $backend
try {
    $source | & $python -B - $mode
    if ($LASTEXITCODE -ne 0) { throw 'Disposable fixture recovery did not complete.' }
} finally {
    Pop-Location
}
