# FoodBridge Railway operations

The signed APK connects to `https://api-production-26378186.up.railway.app/api/v1`. The existing deployment on Railway is **FoodBridge → production**. The original setup and investigation logs are in the [deployment archive](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/RAILWAY_DEPLOYMENT.md).

## Services and data

| Item | Configuration |
| --- | --- |
| API | One FastAPI worker and replica, public Railway HTTPS, healthcheck path `/api/v1/ready`, target port 8080 |
| MySQL | Pinned image `mysql:8.4.13.1`, private port 3306, database `foodbridge_showcase`, Alembic revision `0013` |
| Persistent volume | `mysql-volume-zxJt` at `/var/lib/mysql` in the last verified configuration |
| Credentials | API runtime account `foodbridge_app` has DML privileges only. The separate `foodbridge_migrate` account remains locked between approved forward migrations. Deployment variables and signing materials live outside Git. |

The verified MySQL start command sets the InnoDB buffer pool to 64 MiB, limits global connections to 30, and disables Performance Schema and MySQL X Protocol.

```text
/usr/local/bin/docker-entrypoint.sh mysqld --innodb-buffer-pool-size=64M --max-connections=30 --performance-schema=OFF --mysqlx=0
```

Expected MySQL settings include InnoDB doublewrite and binary logging enabled, commit flushing and binlog sync set to 1, and foreign-key checks enabled. The API uses private networking to reach MySQL. An operator can use the private MySQL Console or Railway SSH to inspect the schema or perform a backup. The original guide records the [restricted accounts](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/RAILWAY_DEPLOYMENT.md#d43-create-the-schema-and-provision-restricted-accounts) and [API variable contract](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/RAILWAY_DEPLOYMENT.md#3-set-up-api-variables-and-run-the-migrations).

## Health and readiness

```powershell
$api = 'https://api-production-26378186.up.railway.app/api/v1'
Invoke-RestMethod -Uri "$api/health" -TimeoutSec 30 -ErrorAction Stop
Invoke-RestMethod -Uri "$api/ready" -TimeoutSec 30 -ErrorAction Stop
```

Both endpoints return HTTP 200 with `{"status":"ok"}` when the deployment is ready. Readiness checks the configured database identity, schema, and authentication and pickup-code configuration. Check that the MySQL volume is mounted, the MySQL service is ready, and the API is Active before running the Android walkthrough.

## D4 acceptance on Railway Trial

The API and MySQL completed hosted acceptance on 2026-12-19. The verified workflow covered synthetic account setup, administrator approval, donation publication with and without a photo, discovery, reservation, pickup privacy, and one OTP completion. The same data was visible after an API redeploy. The backup and isolated restore rehearsal subsequently passed. [Hosted acceptance record](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/RAILWAY_DEPLOYMENT.md#d4-acceptance-on-railway-trial)

## D5 acceptance and local delivery

On 2026-12-20, the signed `com.amitg21.foodbridge` APK (version name `0.4.0`, version code `7`) completed the physical Android 13 mobile-data walkthrough. The donor and recipient each recorded one new confirmed pickup after handover. APK signature, alignment, ARM64 packaging, and the embedded HTTPS URL were verified. [Full APK acceptance](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/RAILWAY_DEPLOYMENT.md#d5-acceptance-and-local-delivery)

The release asset is [FoodBridge-arm64-v7.apk](https://github.com/amitg21/FoodBridge/releases/download/v0.4.0/FoodBridge-arm64-v7.apk). Its SHA-256 is `7f5e16cca1425700b18119ad1f81403293ef18c022120f2d1d4941f70d13af36`.

## Trial to Free handover

**Pre-cutover check (2026-12-20).** The owner's CLI showed the FoodBridge production API and MySQL online. MySQL used `mysql:8.4.13.1` and the attached `mysql-volume-zxJt` at `/var/lib/mysql` showed 170 MB used. The separate `mysql-volume` remained detached and showed 155 MB used. Keep both volumes while reviewing the eventual one-volume handover. The Plans screenshot showed **27 days remaining** and **$4.74 of Trial credit**. The visible upgrade option was Hobby. Free cutover remains pending.

The Windows restore method first passed on a synthetic SQL fixture in a new temporary MySQL 26.10 data directory. It used a unique shared-memory connection, verified that TCP was disabled, and returned revision `0013` and the expected two fixture rows after import. This work covers requirements matrix rows **34–35**. [Requirements matrix](https://github.com/amitg21/FoodBridge/blob/42ae8dad817b46552cead0bb0240531b16c409bc/docs/FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

**Backup and restore rehearsal passed on 2026-12-20.** The encrypted export matched its recorded checksum, and a restore in a disposable MySQL instance reproduced schema revision `0013` and the expected showcase row counts. Keep the existing test-restored archive. Take a fresh verified export before switching if the showcase data changes.

1. **Back up before Trial expires.** Note the remaining credit, end date, MySQL image tag, volume attachment and schema revision. When hosted data exists, record baseline row counts for the synthetic donor, donation and reservation data. Make a protected logical backup while the database is reachable, and repeat it after the last write before cutover. Use the private MySQL container shell:

   ~~~sh
   (
     set -eu
     umask 077
     dump=$(mktemp /tmp/foodbridge-showcase.XXXXXXXX.sql)
     trap 'rm -f -- "$dump"' EXIT
     mysqldump --protocol=socket --user=root --password --single-transaction --quick \
       --no-tablespaces --set-gtid-purged=OFF --hex-blob foodbridge_showcase > "$dump"
     test -s "$dump"
     sha256sum "$dump"
     wc -c < "$dump"
     trap - EXIT
   )
   ~~~

   If the CLI presents a first-time SSH host key you cannot verify, cancel the prompt and open **MySQL → Console** in the signed-in Railway dashboard. Download the generated path via the adjacent **Files** panel into the owner's protected `C:\Users\amitg\FoodBridgeBackups` directory. Verify `Get-FileHash -Algorithm SHA256 -LiteralPath 'PATH-TO-DOWNLOADED-DUMP.sql'` against the remote checksum. Use 7-Zip with file-name encryption and a private passphrase for the retained off-platform archive. Rehearse restoring the verified dump into an isolated disposable target. Remove the exact temporary export after verifying the archive and restore. Keep app and migration credentials and the signing secrets separately in approved private storage. The database dump does not carry those variables or recreate MySQL user grants. [Railway staff guidance on Console and Files](https://station.railway.com/questions/confirm-ssh-host-fingerprint-for-ssh-rai-8cd06fc6)
2. **Switch only when offered.** Open the same workspace's Plans page after the Trial ends and choose recurring Free if the dashboard offers it without payment information. Railway says services stop when the Trial ends and documents a Free switch followed by a redeploy. Its retention guidance also warns that Trial volumes can be deleted 30 days after credit expiration. Treat volume retention through the switch as unverified and keep the off-platform backup. If Free is unavailable, leave the services stopped and retain the backup. [Free plan and Trial data retention](https://docs.railway.com/pricing/free-plan)
3. **Redeploy MySQL first.** Keep the same project, pinned compatible image, service and existing volume attached at `/var/lib/mysql` if retained. Keep MySQL private. Check actual schema revision, restricted grants and preserved row counts against the pre-switch record. If the volume or data is missing, pause the API and get approval for the recovery target. Restore the verified backup to a fresh isolated schema with dedicated accounts. Follow the one-volume Free limit and leave any retained copy intact.
4. **Redeploy the API and verify persistence.** Use the reviewed source revision and the existing private database reference and signing secrets. Verify liveness, readiness and HTTPS access if previously accepted. Sign in with a fictional account, confirm pre-switch synthetic listing and pickup history, then write one identifiable synthetic record. Redeploy the API and restart the database with the same volume attached, then confirm that both the earlier records and the new record persist at revision `0013` (or the explicitly accepted later revision). Verify sleep/wake behavior, memory, volume use and usage credit on the recurring Free plan. Record the transition, any downtime, the backup validation and the checks actually run.
