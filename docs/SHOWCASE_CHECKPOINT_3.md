# Checkpoint 3 — OTP handover

**Accepted and frozen on 2026-12-11.** The accepted scope includes secure OTP handover, account-isolated OTP retention, and the donor Donations and History separation. Checkpoints 1 and 2 retain their accepted baselines and evidence. Checkpoint 4 owns mandatory geographical discovery and organisation onboarding locations. Checkpoint 5 owns dashboards, statistics and final UX.

## Accepted native and physical evidence

| Check | Accepted result |
| --- | --- |
| Focused native handover test | 1 passed in 0.86 seconds. |
| Original consolidated backend regression | 676 passed in 27.10 seconds. The run reported 22 SQLAlchemy `Result.tuples()` deprecation warnings, deferred for maintenance. |
| Original mobile regression | 118 passed. |
| Later usability backend verification | 54 focused tests passed. |
| MySQL | Development and disposable schemas reached `0009 (head)`. Alembic reported no schema differences. |
| Development migration | Preserved 293 rows across all 11 original application tables, including 3 reservations and their pickup snapshots. Both OTP tables were empty immediately after migration. |
| Backup | Protected backup and SHA-256 verification passed. Backup restoration remains untested. |
| Physical Android 13 | 31/31 checks passed, covering issuance, verification, completion, security limits, privacy, recovery and navigation. |
| Targeted native MySQL regression | 2 passed in 1.16 seconds, covering the donor view and split-handover cases. |
| Targeted physical Android 13 retest | 17/17 checks passed under the prior policy. Donations and History are accepted. The two checks requiring OTP clearing on backgrounding and account switching are superseded by the retention policy below. |
| Latest consolidated mobile regression | 124 passed. TypeScript, ESLint, Ruff and applicable dependency checks passed in the checkpoint's verification runs. |
| Final physical Android 13 OTP retention acceptance | 10/10 passed on 2026-12-11. |

## Managed verification

| Check | Observed result |
| --- | --- |
| Mobile regression | 118 passed. TypeScript, ESLint and the Android development bundle export passed. |
| Backend runnable subset | 227 passed. The run excluded MySQL tests and four modules whose HTTP TestClient setup requires a working Windows asyncio loopback socket. There were 282 deselections among the collected modules. The unrestricted non-MySQL attempt stalled in asyncio's socket-pair setup. |
| Backend static checks | Ruff lint, Ruff formatting and `pip check` passed. |
| Migration review | PowerShell parsed, the embedded helper compiled, and Alembic regenerated the same offline SQL. Offline guard checks exercised least-privilege matching, the lifecycle definition and a backup INSERT covering an existing reservation. |
| Live checks | These checks were run in native Windows and are recorded above. |

## Requirements and behaviour

| Approved requirement | Accepted behaviour and evidence |
| --- | --- |
| Donor-issued six-digit OTP and bounded verification | Verified donor owners issue and verified recipient owners verify. Leading zeroes, expiry at five minutes or the earlier pickup deadline, stale code rejection, three issuances and five failed attempts per rolling 15 minutes, and durable budgets passed the handover checks. |
| Exactly-once handover and completion history, including zero unreserved servings | The split-handover checks verified one audit, receipt and counter transfer at zero availability, with the other hold preserved. Both parties see completion in scoped history. |
| Cancellation, expiry and one-time release | Disposable MySQL covered races and rollback. The winning transition applies one counter change, and a released pickup cannot complete. |
| Immutable pickup place, privacy and recovery | The frozen active pickup place survives edits to the saved donor place. History and receipts omit precise details. Access is rechecked after suspension, account switch, backgrounding and connectivity loss. |
| Offline read-only handling and ambiguous mutation recovery | After an uncertain issue reply, refresh status before explicit reissue. After an uncertain verification reply, read the pickup first and, when eligible, retry with the same key and manually entered code. The shared mutation workflow stores operation metadata only. Final retention acceptance covers offline hiding and restoration. |

[Approved traceability matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix) · [API contract](API.md#checkpoint-3-direct-handover) · [Database contract](DATABASE.md#checkpoint-3-direct-handover-transactions)

Completion changes reservation lifecycle and donation counters. Partial completion preserves remaining holds and the existing available balance. Full completion leaves the donation's existing `OPEN` lifecycle with zero availability, and the donor sees it in History. Donations shows future open listings with available servings or active holds, including fully reserved listings awaiting pickup. History covers completed, expired, cancelled and closed listings. The API filters before counting and paging, and both tabs re-read their scoped lists when focused or refreshed. Completion preserves the permanent edit restriction, and nonzero completed servings keep donation cancellation unavailable. Donor reservation history and recipient pickup history include `COMPLETED` with its timestamp and quantity.

The donor app holds a freshly received code in nonpersistent process memory, scoped to the account, organisation, reservation and issuance. Navigation, backgrounding and switching accounts preserve that copy until its original expiry. Codes are hidden in the background, while a different account is active, and during uncertain connectivity. Reopening the reservation after any of those events requires a fresh authorised status read for the original donor before showing the same issuance and expiry. The read uses no issuance allowance. While displayed, the app checks for a changed issuance or access every three seconds. Expiry, observed completion, supersession, confirmed authorisation loss or process termination clears the retained code. Obsolete responses cannot validate a code for the current account. Issue replays carry null for the code. If the digits are unavailable locally, the donor can explicitly reissue within existing limits. Recipient OTP input and its recovery continue to use the existing scoped workflow.

## Accepted physical usability retests under the historical policy

All 17 checks passed. Step 2 records the superseded backgrounding and account-switch clearing checks. The other results, including the Donations and History separation, remain accepted.

1. Issue one donor code, go back to donation details and reopen the reservation. Confirm the same digits and expiry return after the status check. The recipient should be able to use that code without a reissue.
2. Background the app or switch accounts and reopen. Confirm the active-code message displays without digits and that reissue is explicit. Confirm expired, replaced or completed codes stay hidden.
3. Check Donations and History with an available listing, a fully reserved listing and a terminal listing. Open an awaiting pickup from Donations. Partially complete the split and check Donations still includes it. Fully complete it and check History on return. An expired or cancelled listing should also appear only in History after refresh. If the dataset spans pages, check Load more on both tabs and Back from details.

## Final OTP retention Android acceptance

All ten physical Android 13 checks passed on 2026-12-11.

1. The same OTP and original expiry returned after backgrounding.
2. The OTP stayed hidden during backend connectivity loss.
3. The same OTP returned after successful connectivity recovery.
4. Other accounts could not access the donor's OTP.
5. Returning to the original donor restored the same OTP.
6. Restoration used no additional issuance allowance.
7. An expired OTP stayed hidden.
8. A superseded OTP stayed hidden.
9. A completed pickup's OTP stayed hidden.
10. Terminating the app process cleared retained OTPs.

## Final usability verification

The revised OTP retention policy passed all 124 mobile regression tests, TypeScript, ESLint and the ten targeted Android checks above.

The previous consolidated mobile regression passed 123 tests. TypeScript and ESLint passed. The managed backend run passed 54 focused tests, and an isolated SQL check verified list filtering, counts, ordering and offsets. Ruff lint and formatting passed. The managed MySQL listener timed out, and the subsequent native run passed both focused cases as recorded above.

The accepted native MySQL commands for the donation view change are kept here for reference.

```powershell
$foodBridgePython = '.\.venv\Scripts\python.exe'
& $foodBridgePython -m alembic -x target=test current --check-heads
if ($LASTEXITCODE) { throw 'Expected disposable MySQL at its existing revision 0009 head.' }
$foodBridgeTests = @(
    'tests/test_reservations_mysql.py::test_donor_views_filter_before_paging_and_keep_the_default_list'
    'tests/test_reservations_mysql.py::test_handover_completes_full_split_exactly_once_and_keeps_scoped_history'
)
& $foodBridgePython -m pytest -x --tb=short @foodBridgeTests
if ($LASTEXITCODE) { throw 'Focused donation-view verification failed.' }
```

## Deferred dependency maintenance

- Expo `58.0.26 → ~58.1.2`, five additional Expo package compatibility updates, npm `11.19.1 → 12.2.3`, and the Expo Go update supporting SDK 59 were reported. Checkpoint 3 uses the existing baseline.
- Before Checkpoint 4 implementation, evaluate a coordinated SDK 59 upgrade, Android 13 and Expo Go compatibility, and the required map and location libraries. Dependency upgrades require separate approval.

## Provision the OTP secret

From the repository root, use native PowerShell 5.1. This command adds a new independent random key to the existing ignored root `.env`. It refuses an existing `OTP_SECRET` assignment. Preserve a populated key across backend restarts and avoid any terminal transcript. Leave `JWT_SECRET` as provisioned.

```powershell
@'
import re
from pathlib import Path
from secrets import token_urlsafe

path = Path(".env")
current = path.read_text(encoding="utf-8-sig")
if re.search(r"(?mi)^\s*(?:export\s+)?OTP_SECRET\s*=", current):
    raise SystemExit("OTP_SECRET already exists. Preserve a valid key or review rotation first.")
with path.open("a", encoding="utf-8") as output:
    output.write("\nOTP_SECRET=" + token_urlsafe(32) + "\n")
print("OTP_SECRET configured. Restart the backend.")
'@ | & .\backend\.venv\Scripts\python.exe -
if ($LASTEXITCODE) { throw 'OTP provisioning did not complete.' }
```

When provisioning a blank placeholder, remove the blank line privately before running the command. A missing, invalid or JWT-identical value disables OTP endpoints with a sanitised dependency error. Health, readiness and authentication retain their own settings. Keep the key out of mobile configuration, Git, backups of source meant for sharing, and terminal output.

This revision uses one active key with no key ring. For a planned rotation, stop new OTP activity, let all reservations with issuance history reach a terminal state and let outstanding 24-hour verification receipts expire before replacing the key. Replacing it early breaks old code checks, exact keyed verification replay and repeat-tag continuity. Treat that case as a separate incident recovery decision. Committed completion history still comes from the reservation and audit records.

## Native MySQL and migration review

- Review the [revision source](../backend/alembic/versions/0009_reservation_otp.py), [generated SQL](showcase-0008-to-0009.sql) and [guarded PowerShell procedure](../scripts/upgrade-showcase-0009.ps1). The offline SQL is for review. Use the guarded procedure for development after separate approval.
- The managed shell received PyMySQL connection error 2003 with Windows socket error 10013 on `127.0.0.1:3306` for development runtime and disposable migration settings. Live revision and grants were therefore unavailable. The native developer first checks the configured disposable target and the development migration account. Use the reported missing privileges to scope any administrator grant.

From the repo root, inspect the development migration account. This mode authenticates the dedicated account and reports missing privileges without creating a backup or applying DDL.

```powershell
& .\scripts\upgrade-showcase-0009.ps1 -InspectGrants
```

From `backend/` inspect the isolated disposable account and schema before retrying the regression. Its existing migration test also checks the runtime account's DML-only grants. Run this with other disposable test runs stopped. This is a read-only inspection.

```powershell
@'
from app.core.config import load_test_database_settings
from app.core.database import Database
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

settings = load_test_database_settings()
if settings.port != 3306:
    raise SystemExit("Expected local MySQL port 3306.")
database = Database(settings)
try:
    with database.engine.connect() as connection:
        target = connection.exec_driver_sql("SELECT DATABASE(), CURRENT_USER(), CURRENT_ROLE()").one()
        if target != ("foodbridge_test", "foodbridge_test@127.0.0.1", "NONE"):
            raise SystemExit("Unexpected authenticated target or role.")
        tables = set(inspect(connection).get_table_names())
        revision = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
        print("Revision:", revision)
        for grant in connection.exec_driver_sql("SHOW GRANTS").scalars():
            print(grant)
        quote = connection.dialect.identifier_preparer.quote_identifier
        populated = {}
        for table in sorted(tables - {"alembic_version"}):
            count = connection.exec_driver_sql(f"SELECT COUNT(*) FROM {quote(table)}").scalar_one()
            print(table, count)
            if count:
                populated[table] = count
        if populated.get("reservations"):
            print("Candidate split-handover fixtures (reservation, donation, lifecycle):")
            for row in connection.exec_driver_sql(
                "SELECT r.id, r.donation_id, r.status FROM reservations r "
                "JOIN donations d ON d.id = r.donation_id "
                "JOIN organisations o ON o.id = d.donor_org_id "
                "WHERE o.name = %s AND d.food_name = %s AND d.collection_deadline = %s "
                "AND r.created_at = %s AND r.servings IN (3, 7) ORDER BY r.donation_id, r.id",
                ("Synthetic donor", "Fictional stew", "2035-01-04 12:00:00", "2035-01-01 12:00:00"),
            ):
                print(*row)
        if populated:
            raise SystemExit("Disposable schema contains rows. Identify exact fixture IDs and dependencies before retrying.")
except SQLAlchemyError:
    raise SystemExit("Could not inspect the disposable database, revision, or grants.") from None
finally:
    database.engine.dispose()
'@ | & .\.venv\Scripts\python.exe -
if ($LASTEXITCODE) { throw 'Disposable preflight stopped. Review its output before retrying.' }
```

Revision `0009` needs `ALTER`, `CREATE` and `INSERT` on `reservations`, plus `CREATE` for the two new tables and `REFERENCES` on their FK parents. The existing Alembic marker and backup reads use the existing grants. The disposable migration cycle also uses its established `DROP` permission. The native operator confirmed table-scoped `ALTER` on `reservations` was required for `foodbridge_test` and `foodbridge_migrate`, and the development migration account passed inspection. The runtime account uses its existing `SELECT`, `INSERT`, `UPDATE`, and `DELETE`.

### Native regression retry

The first native run collected 676 tests and stopped after 456 passed and one failed in 24.15 seconds. The split-handover test reused the donor's first issuance key for the second reservation. The service binds a live key to actor and operation and returns HTTP `409 IDEMPOTENCY_CONFLICT` when the request fingerprint changes. The error envelope led to the reported missing `issuance_id`. The test now asserts that rejection and uses a fresh key for the second reservation. The issuance helper validates status and the typed success envelope and reports only allowlisted error codes on failures.

If the disposable preflight reports rows, use its table counts and candidate IDs to review the exact fixture and all referencing records before planning recovery. The fixture's normal teardown removes its rows in dependency order. The candidate query is for identification only, and the managed session could not establish whether any rows remain.

After a clean disposable preflight, run this focused check from `backend/`, then run the consolidated backend verification below if it passes.

```powershell
$foodBridgePython = '.\.venv\Scripts\python.exe'
& $foodBridgePython -m pytest -x --tb=short 'tests/test_reservations_mysql.py::test_handover_completes_full_split_exactly_once_and_keeps_scoped_history'
if ($LASTEXITCODE) { throw 'Focused split-handover regression failed.' }
```

After the native regression passes and separate development migration approval is recorded, stop all development writers and terminal transcripts. Run this from the repository root using native PowerShell 5.1.

```powershell
& .\scripts\upgrade-showcase-0009.ps1
```

The procedure authenticates `foodbridge_dev` and the migration account, checks exact `0008`, verifies a private dump and SHA-256, and compares counts and ordered row hashes across all eleven original application tables, including `reservations` and pickup snapshots. It checks definitions before and after, allowing the reviewed lifecycle check change on `reservations`. The backup and verification output stay in the protected backup directory. It requires `0009 (head)`, clean Alembic comparison and both OTP tables empty immediately after upgrade. Backup restore remains unexercised. If a failure follows the DDL attempt marker, keep writers stopped and inspect the revision and schema before any forward recovery.

## Consolidated native verification

From `backend/`, run serially after grant inspection. The historical migration test cycles only the disposable schema. It reflects the `0008` source schema before preserving active, cancelled and expired reservation rows, pickup snapshots, audit data and receipt data.

```powershell
$foodBridgePython = '.\.venv\Scripts\python.exe'
& $foodBridgePython -m pytest -x --tb=short
if ($LASTEXITCODE) { throw 'Backend regression failed.' }
& $foodBridgePython -m alembic -x target=test current --check-heads
if ($LASTEXITCODE) { throw 'Disposable revision check failed.' }
& $foodBridgePython -m alembic -x target=test check
if ($LASTEXITCODE) { throw 'Disposable schema comparison failed.' }
& $foodBridgePython -m ruff check .
if ($LASTEXITCODE) { throw 'Backend lint failed.' }
& $foodBridgePython -m ruff format --check .
if ($LASTEXITCODE) { throw 'Backend formatting failed.' }
& $foodBridgePython -m pip check
if ($LASTEXITCODE) { throw 'Backend dependency check failed.' }
```

From `mobile/` run `npm run test`, `npm run typecheck` and `npm run lint` if reproducing the managed results. The dependency baseline is unchanged.

## Original physical Android 13 acceptance walkthrough

This walkthrough records the original 31/31 pass. In step 3, OTP hiding during backgrounding and account switching still applies. The historical clearing expectations are superseded by [final retention acceptance](#final-otp-retention-android-acceptance).

After the approved development upgrade and OTP provisioning, use the native [USB setup](../README.md#usb-on-windows) with Expo Go 58.0.5 and the established `adb reverse` ports 8000 and 8081. Start Uvicorn on loopback with demo mode, use the application account, confirm health and readiness return 200, and start Metro from `mobile/` with `npm exec -- expo start --go --localhost --port 8081 --clear`. Use fictional donor and recipient accounts, places and food throughout. Keep OTP digits and addresses out of recordings or diagnostics.

1. With a verified donor and two verified recipients, reserve 3 and 7 servings of a 10-serving listing. Check that Browse hides it, donor counters read 10 reserved and zero available, and neither recipient sees the other's reservation.
2. Issue a code from donor reservation details. Reissue and check expiry and status. Try the superseded and a wrong code from the recipient, then confirm the current code. Verify a 3-serving completion at zero available, 7 servings still reserved, and a matching history entry on both sides without precise pickup fields. Complete the other hold and check 10 completed, zero reserved, zero available and unchanged donation lifecycle.
3. Use spare fixtures to check expiry, the attempt lock, issuance limits, suspension and release. Check the address and donor code disappear on background, account switch and stale access. Refresh after a connection interruption during an OTP action and verify the current state before repeating anything. Exact committed-response replay and transaction races are also exercised by the disposable MySQL tests.
4. Confirm the existing donor and recipient tabs, Back navigation, readable expiry and lockout feedback, numeric entry and accessibility labels. Record observed outcomes and any unresolved environment constraints. The managed ADB daemon on port 5037 could not start, so physical results must come from native Windows and the connected phone.
