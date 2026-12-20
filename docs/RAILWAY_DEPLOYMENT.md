# FoodBridge Railway Free runbook

Gate D4 authorises provisioning and deployment. Gate D5 covers maps, signing and standalone Android acceptance. Use fictional accounts, pins, food and photos throughout the hosted showcase. [Approved requirements 2–4, 8, 10–11, 13–19, 26, 28, 32, 34–37](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

**D3 local acceptance is recorded below.** The owner approved running Linux and hosted verification directly on Railway in D4. The Windows/Expo Go workflow requires no local Docker, WSL, Linux, hardware virtualization or Android emulator. No GitHub Actions workflow is needed for this check. Verify the image, credentials, fresh database and container readiness privately before creating the API's public domain. [D3 local acceptance](#d3-local-acceptance)

## 1. Verify the workspace plan

The owner confirmed the workspace shows **Trial**, the empty project is named **FoodBridge**, and the dashboard currently offers no switch to recurring Free. D4 may use the available one-time Trial credits without a payment card. The [Trial to Free handover](#trial-to-free-handover) applies when recurring Free becomes available.

**Account networking gate.** Sign in, open [Railway verification](https://railway.com/verify) or the workspace's Plans page, and confirm the active FoodBridge workspace's status. Record Full Trial, Limited Trial, or status unavailable, along with remaining trial credit and expiry. Full Trial has full networking. Limited Trial restricts outbound connections and available ports. Use Railway's GitHub verification flow if requested and keep the existing project empty until networking eligibility is confirmed. A Trial billing label or a connected GitHub account alone does not establish Full Trial eligibility. After provisioning, verify actual private DNS/MySQL connectivity in the hosted environment and HTTPS outbound access to Photon separately. [Free plan and Trial](https://docs.railway.com/pricing/free-plan) · [Private networking](https://docs.railway.com/networking/private-networking)

**Observed:** On 2026-12-18, Railway's verification link redirected to the signed-in workspace's Plans page. The active Trial plan explicitly thanked the owner for verifying the account, and the credit indicator showed 29 days or $5.00 remaining. The verified-account message meets Railway's documented Full Trial networking criterion. The dashboard did not print a separate Full Trial label. The FoodBridge production canvas was empty at the time of inspection, and actual private and outbound connectivity remain to be tested in D4.

**Use recurring Free limits during Trial.** Keep one project, two permanent services (API and MySQL), a third slot only for the temporary Migration service, one replica each and one persistent MySQL volume at or below 0.5 GB. Use at most 1 vCPU and 0.5 GB RAM per service. Set replica limits under Settings → Deploy → Replica Limits where available, and verify peaks during startup, migrations and synthetic acceptance. Measure sleep and wake behavior and monitor shared credit. Free currently includes $5 of usage per month, and services stop when the allowance is exhausted. [Free plan and Trial](https://docs.railway.com/pricing/free-plan) · [Resource controls](https://docs.railway.com/pricing/cost-control) · [Serverless](https://docs.railway.com/deployments/serverless)

Create a project in the dashboard. In Windows PowerShell 5.1:

~~~powershell
npm install --global @railway/cli
railway --version
railway login
Set-Location 'C:\Users\amitg\Projects\FoodBridge'
~~~

Select the intended project and environment. For each Railway upload, stage the backend from the same approved Git commit in a fresh temporary directory. This limits what the CLI can send before Railway applies the Docker build-context rules. Run the following from the repository root after the commit is reviewed and D4 is approved:

~~~powershell
$fbCommit = (git rev-parse --verify HEAD).Trim()
git ls-tree -r --name-only $fbCommit -- backend/.dockerignore backend/Dockerfile backend/requirements.txt backend/alembic.ini backend/alembic backend/app
$fbUpload = Join-Path $env:TEMP ("FoodBridge-Railway-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $fbUpload | Out-Null
$fbArchive = Join-Path $fbUpload "backend-source.zip"
$fbBackendPaths = @("backend/.dockerignore", "backend/Dockerfile", "backend/requirements.txt", "backend/alembic.ini", "backend/alembic", "backend/app")
git archive --format=zip --output=$fbArchive $fbCommit -- $fbBackendPaths
if ($LASTEXITCODE -ne 0) { throw "Backend archive failed." }
Expand-Archive -LiteralPath $fbArchive -DestinationPath $fbUpload
Set-Location -LiteralPath $fbUpload
railway link
~~~

Verify the archive's file list during review. The Docker context and image copy the runtime requirements, Alembic configuration and migrations, and application code. Keep local .env files, databases, dumps and signing keys outside the upload. Keep runtime settings in Railway variables and deliver migration credentials only to the private Migration service. [CLI installation](https://docs.railway.com/cli/install) · [CLI upload](https://docs.railway.com/cli/up) · [Docker build context](https://docs.docker.com/build/concepts/context/#dockerignore-files)

## 2. Create private MySQL

### D4.2 Provision the private database service

After confirming account networking eligibility, create one empty service named **MySQL** in the approved FoodBridge environment. Attach one volume at `/var/lib/mysql` within the recurring Free limits above. Under the service's Variables, set `MYSQL_ROOT_HOST=localhost` and set `MYSQL_ROOT_PASSWORD` to a fresh value stored privately. Use the official public Docker image `mysql:8.4.13.1` as the service source, with the default entrypoint and start command. This pins the MySQL 8.4 LTS candidate without automatically creating a public endpoint. Keep both public domain and TCP proxy unset. Review and deploy the image, variables and volume together. [Official MySQL image](https://hub.docker.com/_/mysql) · [Service sources](https://docs.railway.com/services) · [Railway volumes](https://docs.railway.com/volumes) · [Staged changes](https://docs.railway.com/deployments/staged-changes)

Record the exact image tag (and digest if shown), successful startup log, mount path, private networking and initial memory and volume usage when available. MySQL 8.4 compatibility remains pending until the fresh schema migrates and the workflow passes. The accepted Windows baseline uses MySQL 26.10. Stop and inspect any startup, Free-plan or volume failure before creating schemas or accounts.

**Owner-confirmed startup evidence:** Image `mysql:8.4.13.1` reported MySQL `8.4.13` ready on port `3306`. Observed idle usage was approximately 0.003–0.008 vCPU, 475 MB of memory, 163 MB of disk and 0 B/s of public traffic. The Trial dashboard did not allow lowering its 2 vCPU / 1 GB replica ceilings. The traffic reading is a measurement; confirm the endpoint settings independently. Startup verification passed for the original configuration. Recurring Free fit is still unverified.

#### MySQL memory profile for recurring Free

At approximately 475 MB idle, the original configuration leaves little headroom under the 0.5 GB Free memory ceiling. Before creating the schema and accounts, set the following one-line **Start Command** in **MySQL → Settings → Deploy** and redeploy the MySQL service with its existing volume and image:

~~~text
/usr/local/bin/docker-entrypoint.sh mysqld --innodb-buffer-pool-size=64M --max-connections=30 --performance-schema=OFF --mysqlx=0
~~~

Railway replaces the image entrypoint when a custom start command is set. This command explicitly calls the pinned image's original entrypoint so it still handles startup and the mounted data directory. Keep the mount at `/var/lib/mysql` and preserve the existing root variables. Clearing the custom command restores the image's default startup. [Railway Start Command](https://docs.railway.com/deployments/start-command) · [Official MySQL image](https://hub.docker.com/_/mysql)

- The 64 MiB InnoDB buffer pool reduces the data and index cache. The trade-off is potentially more disk I/O.
- The 30-connection global cap bounds simultaneous client memory use. The planned per-account caps are 20 for the API and two for migrations, leaving room for operator sessions. The API uses one Uvicorn worker, a concurrency limit of 16 and SQLAlchemy `NullPool`.
- Disabling Performance Schema saves instrumentation memory at the cost of fewer MySQL diagnostics. Disabling X Plugin removes the unused X Protocol; PyMySQL, Alembic and the operator client continue to use classic MySQL on port `3306`.
- Preserve the current InnoDB engine, doublewrite, redo, binary logging and flush settings. Keep SQL mode, foreign-key enforcement, character sets, collation, packet limits, locking and transaction isolation unchanged. The application uses explicit `READ COMMITTED` and `REPEATABLE READ` sessions. Source review found no dependency on Performance Schema or X Protocol in the application or migrations. [MySQL memory use](https://dev.mysql.com/doc/refman/8.4/en/memory-use.html) · [InnoDB settings](https://dev.mysql.com/doc/refman/8.4/en/innodb-parameters.html) · [Disabling X Plugin](https://dev.mysql.com/doc/refman/8.4/en/x-plugin-disabling.html)

**Railway metrics observed:** On 2026-12-18, the supplied dashboard screenshots show MySQL memory dropping from 472 MB at 23:01 (provisional sample) to 199 MB at 23:09 (solid sample). The 199 MB sample is below the idle target. The screenshot does not independently verify effective MySQL settings, the active volume, readiness, or peak usage under load.

**CLI status observed:** The owner linked FoodBridge's Railway `production` environment and reported MySQL Online on `mysql:8.4.13.1`. The CLI shows `mysql-volume-zxJt` attached at `/var/lib/mysql` and a separate detached `mysql-volume`. Leave both in place, confirm the active data directory, and reconcile the detached volume before recurring Free handover. Free permits one persistent volume. No volume removal is authorised by this evidence.

**Effective profile verified:** From the signed-in Railway Console, the owner reported `innodb_buffer_pool_size=67108864`, `max_connections=30`, and `performance_schema=OFF` from a read-only query. Together with the 199 MB sample, this confirms the intended configuration and idle headroom. Before schema provisioning, verify the server's active data directory, durability, transaction and foreign-key defaults, X Plugin status, and absence of the planned schema and accounts. Peaks and recurring Free behavior under load remain unverified.

**D4.3 read-only preflight passed by owner report.** The live server uses `/var/lib/mysql/` on port `3306`, InnoDB, enabled foreign-key checks and doublewrite, `innodb_flush_log_at_trx_commit=1`, binary logging on with `sync_binlog=1`, `REPEATABLE-READ` and strict SQL mode. The X Plugin is inactive. Only `root@localhost` exists among the preflight accounts, and neither the target schema nor the two planned accounts exists. `partial_revokes=OFF`, so use the escaped schema name in both grants below. Schema and account creation, grant verification and migrations are still pending.

**Repeatable verification:** After redeploy, confirm the same mounted volume, no public endpoint, and startup readiness on port `3306`. In the first private MySQL session, before issuing the D4.3 schema statements, capture the following:

~~~sql
SHOW GLOBAL VARIABLES WHERE Variable_name IN (
  'port', 'datadir', 'innodb_buffer_pool_size', 'max_connections',
  'performance_schema', 'innodb_flush_log_at_trx_commit', 'sync_binlog',
  'log_bin', 'innodb_doublewrite', 'transaction_isolation',
  'foreign_key_checks', 'sql_mode', 'default_storage_engine'
);
SELECT COUNT(*) AS active_x_plugin
FROM information_schema.PLUGINS
WHERE PLUGIN_NAME = 'mysqlx' AND PLUGIN_STATUS = 'ACTIVE';
~~~

Expect `innodb_buffer_pool_size=67108864`, `max_connections=30`, `performance_schema=OFF`, port `3306` and `active_x_plugin=0`. Verify `innodb_flush_log_at_trx_commit=1`, `sync_binlog=1`, InnoDB and enabled foreign-key checks, and investigate any discrepancy before D4.3 writes. Confirm that binary logging and doublewrite remain enabled. Recheck memory after the server settles. A practical idle target is around 400 MB or lower to leave room for workload peaks. Recheck peak memory and disk during startup, migration to `0013`, simultaneous reservation attempts, photo upload and pickup acceptance. The larger Trial ceiling and dashboard sampling can hide short peaks that matter on Free. The configuration does not hard-cap total memory or storage. Monitor temporary files, photos and binary logs against the 0.5 GB volume while retaining the backup and recovery plan. Re-verify startup, persistence, cold starts and usage on recurring Free.

### D4.3 Create the schema and provision restricted accounts

Open **MySQL → Console** in the signed-in Railway dashboard. This browser shell avoids a separate native SSH host-key check. Use this route if the CLI offers a first-time host key you cannot verify. Railway does not publish an authoritative known-hosts entry or attest individual gateway keys. In the Linux container, run `mysql --protocol=socket --user=root --password` and enter the service's root password privately. Complete the read-only checks above before running the schema and account statements below. Save the generated account passwords in your own password manager. [Railway staff guidance on Console and host keys](https://station.railway.com/questions/confirm-ssh-host-fingerprint-for-ssh-rai-8cd06fc6)

~~~sql
SELECT VERSION(), @@GLOBAL.partial_revokes, @@SESSION.sql_mode,
       @@SESSION.transaction_isolation, @@SESSION.foreign_key_checks;
CREATE DATABASE foodbridge_showcase CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'foodbridge_app'@'%' IDENTIFIED BY RANDOM PASSWORD WITH MAX_USER_CONNECTIONS 20;
CREATE USER 'foodbridge_migrate'@'%' IDENTIFIED BY RANDOM PASSWORD WITH MAX_USER_CONNECTIONS 2;
~~~

For `partial_revokes = 0`, use the escaped underscore as shown to scope privileges to the literal schema. For `partial_revokes = 1`, remove the backslash from both schema grants.

~~~sql
GRANT SELECT, INSERT, UPDATE, DELETE
  ON `foodbridge\_showcase`.* TO 'foodbridge_app'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES
  ON `foodbridge\_showcase`.* TO 'foodbridge_migrate'@'%';
SHOW GRANTS FOR 'foodbridge_app'@'%';
SHOW GRANTS FOR 'foodbridge_migrate'@'%';
~~~

Keep root in the private bootstrap session. Confirm exact identities `foodbridge_app@%` and `foodbridge_migrate@%`. Keep the development and test data and passwords on the PC.

**D4.3 grant evidence verified:** The owner supplied both `SHOW GRANTS` outputs. Each account has global `USAGE` and grants on the escaped literal showcase schema only. Runtime has SELECT, INSERT, UPDATE and DELETE. Migration additionally has CREATE, ALTER, DROP, INDEX and REFERENCES. Neither output contains grant authority or global data privileges. The migration job still needs to verify its authenticated identity and schema over the private network before applying DDL.

## 3. Set up API variables and run the migrations

Start with the [D4.4 one-shot migration](#d44-run-the-one-shot-alembic-migration). Apply the API settings below after the migration verification succeeds.

Create an empty service **API** and leave it private, without a public domain or TCP proxy. For the private preflight, set `FOODBRIDGE_PUBLIC_HOST=foodbridge-preflight.up.railway.app` as a configuration placeholder. This value does not create a domain. In Deploy settings, leave the default image start command, use one replica, and set Healthcheck Path to `/api/v1/ready` with a 120-second deployment timeout. The Dockerfile binds to Railway's `PORT`. For the CLI upload leave the Root Directory unset because `--path-as-root` sets the build root to the staged `backend/` tree. [Dockerfile build](https://docs.railway.com/builds/dockerfiles) · [Deployment health checks](https://docs.railway.com/deployments/healthchecks)

In a separate PowerShell at the project root, generate and copy a fresh signing value, paste it into `JWT_SECRET`, then run the generator again for `OTP_SECRET`. Clear the clipboard afterward.

~~~powershell
.\backend\.venv\Scripts\python.exe -c "from secrets import token_urlsafe; print(token_urlsafe(32))" | Set-Clipboard
# Run the generator again for the second key before clearing the clipboard.
Set-Clipboard -Value ''
~~~

| API variable | Value |
| --- | --- |
| FOODBRIDGE_HOSTED_MODE | true |
| FOODBRIDGE_PUBLIC_HOST | Preflight placeholder while private, then the actual generated lowercase *.up.railway.app hostname |
| FOODBRIDGE_DEMO_MODE | false |
| DB_HOST | `${{MySQL.RAILWAY_PRIVATE_DOMAIN}}` |
| DB_PORT | 3306 |
| DB_NAME | foodbridge_showcase |
| DB_USER | foodbridge_app |
| DB_PASSWORD | Restricted runtime password |
| JWT_SECRET and OTP_SECRET | Separate stable secrets |
| JWT_ALGORITHM, ACCESS_TOKEN_MINUTES, REFRESH_TOKEN_DAYS | Defaults HS256, 15, 7 |
| PORT | Railway-assigned listener port |

### D4.4 Run the one-shot Alembic migration

Create a temporary empty **Migration** service in the same Railway environment as MySQL. Use one replica, leave Root Directory, public domain, TCP proxy, healthcheck and volume unset, and set restart policy to Never. Keep the API undeployed until migration verification.

| Migration variable | Value |
| --- | --- |
| FOODBRIDGE_HOSTED_MODE | true |
| FOODBRIDGE_PUBLIC_HOST | foodbridge-preflight.up.railway.app |
| MIGRATION_DB_HOST | `${{MySQL.RAILWAY_PRIVATE_DOMAIN}}` |
| MIGRATION_DB_PORT | 3306 |
| MIGRATION_DB_NAME | foodbridge_showcase |
| MIGRATION_DB_USER | foodbridge_migrate |
| MIGRATION_DB_PASSWORD | Dedicated migration account password |

Set the custom Start Command to the following and apply the Migration service settings. The preflight hostname is a configuration value, so leave public networking unset.

~~~sh
/bin/sh -c "python -m app.cli.migrate_showcase upgrade && python -m app.cli.migrate_showcase current && python -m app.cli.migrate_showcase check"
~~~

Upload the same reviewed backend image source in the linked temporary PowerShell directory:

~~~powershell
railway up backend --path-as-root --service Migration
~~~

Confirm the build uses the reviewed Dockerfile and installs the pinned runtime dependencies. Record the selected MySQL version, the migration job's successful exit, revision 0013 at head, and the clean schema comparison. The showcase command offers upgrade to head, current-head verification and schema comparison. It checks hosted mode, the private hostname, schema, migration account and the server's authenticated identity. Inspect both accounts' grants against the two SQL statements above. Verify the runtime identity has DML on the showcase schema and lacks DDL, grant authority and access to other application schemas. Keep migration credentials out of API and pre-deploy variables. Once confirmed, lock the migration account from private MySQL. Keep the stopped Migration service until the owner approves removal. [Start command](https://docs.railway.com/deployments/start-command)

**Owner-supplied D4.4 logs (2026-12-19 local time):** The Railway Linux AMD64 backend image built with the locked dependencies and `pip check` reported no broken requirements. Image digest `sha256:a1f03e26eb0dd2904a285a81c2762e581b06433a98b8fe0a5ac926bf9de403d6`. The private migration command reported `0013 (head)` and `No new upgrade operations detected.`, followed by the Migration VM stopping. Reaching both checks in the chained command confirms the migration target guard, private database connection and clean schema comparison. The dashboard's terminal deployment status and migration resource peaks remain unconfirmed from these logs. If the attached PowerShell command continues streaming, verify **Migration → Deployments → Completed** in the dashboard and end the local log stream with Ctrl+C. Keep this one-shot deployment as evidence and avoid rerunning it just to regain the prompt. [Railway CLI log streaming](https://docs.railway.com/cli/up) · [Deployment status](https://docs.railway.com/deployments/reference)

MySQL DDL can partially commit. If a migration fails, pause, capture the error, and inspect the revision and applied DDL. Get approval before rebuilding a confirmed empty target. For a populated deployment, rehearse recovery against a restored copy, then implement forward repair with a verified backup.

**D4.4 accepted:** The owner's PowerShell prompt returned naturally and `$LASTEXITCODE` was `0`. Combined with the clean Alembic check and `0013 (head)`, this confirms the one-shot migration succeeded. Migration resource peaks and the separately displayed dashboard status were not reported. Before deploying the private API, lock the migration account in the **MySQL** browser Console and verify the runtime account remains unlocked:

~~~sql
ALTER USER 'foodbridge_migrate'@'%' ACCOUNT LOCK;
SELECT User, Host, account_locked
FROM mysql.user
WHERE User IN ('foodbridge_app', 'foodbridge_migrate')
ORDER BY User;
SELECT version_num FROM foodbridge_showcase.alembic_version;
~~~

Expected results: `foodbridge_app=N`, `foodbridge_migrate=Y` and `0013`. Retain the stopped Migration service until the owner approves removal. Any future migration requires an explicit unlock decision and a subsequent relock. [MySQL account locking](https://dev.mysql.com/doc/refman/8.4/en/account-locking.html)

**D4.4 account lock verified (2026-12-19 local time).** The owner ran the lock and verification queries in the Railway MySQL Console. The lock succeeded, `foodbridge_migrate`@`%` reported `Y`, `foodbridge_app`@`%` reported `N`, and `foodbridge_showcase.alembic_version` contained `0013`.

## 4. Verify the private API, then enable public HTTPS

### D4.5 Deploy and verify the private API

Review the staged API settings and apply them without redeploying by holding Alt while clicking **Deploy**. Check that the API has no public domain or TCP proxy. From the linked temporary PowerShell directory, confirm `railway status` shows FoodBridge in the `production` environment. Upload the same reviewed backend archive from `dd15a57` with the API as the explicit target. [Railway staged changes](https://docs.railway.com/deployments/staged-changes)

~~~powershell
railway status
railway up backend --path-as-root --service API --detach
~~~

`--detach` returns when Railway queues the build. In **API → Deployments**, confirm the Linux container starts successfully and the deployment becomes active. Then open the running **API → Console** in the signed-in Railway dashboard and run the loopback readiness check in its Linux shell. Expect `{"status":"ok"}`. Pause and investigate if startup or readiness fails. [Railway CLI upload](https://docs.railway.com/cli/up) · [Railway health checks](https://docs.railway.com/deployments/healthchecks)

**D4.5 startup and readiness evidence (2026-12-19 local time).** The owner's Railway API logs show a connection-refused probe during VM startup. Uvicorn then completed startup on port `8080`, and Railway reported `replica 1: healthcheck succeeded` for the configured `/api/v1/ready` check. The owner also ran the loopback command in the signed-in API Console and received `{"status":"ok"}`. Hosted readiness checks the authenticated MySQL identity and database, Alembic revision and authentication and OTP configuration. The dashboard's Active label was not reported separately.

~~~sh
python -c 'import os,urllib.request as u; r=u.Request("http://127.0.0.1:"+os.environ["PORT"]+"/api/v1/ready",headers={"Host":"healthcheck.railway.app"}); print(u.urlopen(r,timeout=10).read().decode())'
~~~

### Provision the synthetic administrator while private

In the same API console, check the API process user and dependency consistency. The browser console may have a different user from the application. The Dockerfile runs Uvicorn as UID `10001`, and `pip check` should report `No broken requirements found.` Investigate a different process UID or a dependency error before exposing the API.

~~~sh
awk '/^Uid:/ {print}' /proc/1/status
python -m pip check
~~~

**API runtime checks passed (2026-12-19 local time).** In the Railway API Console, the owner ran `grep ^Uid /proc/1/status` and confirmed all four process UIDs were `10001`. `python -m pip check` reported `No broken requirements found.`

Run the restricted hosted CLI and enter a unique password at both interactive prompts. Save the password privately and record only whether provisioning succeeded.

~~~sh
python -m app.cli.create_admin --hosted --email 'admin@foodbridge.invalid' --display-name 'Showcase administrator'
~~~

**Private administrator provisioning passed (2026-12-19 local time).** The owner reported that the restricted hosted CLI created the synthetic administrator successfully.

### Check the deployed API packages before public HTTPS

While the API remains private, run the entire block in its Railway Console. It uses the running image's Debian source package versions and installed Python distributions. It sends package names and versions to the OSV advisory API and prints any matched IDs. The native-library versions printed separately require their own advisory review. [OSV batch query](https://google.github.io/osv.dev/post-v1-querybatch/) · [Debian package query fields](https://manpages.debian.org/trixie/dpkg/dpkg-query.1.en.html)

~~~sh
python - <<'PY'
import json
import platform
import ssl
import subprocess
from importlib.metadata import distributions
from urllib.request import Request, urlopen

from PIL import features
from cryptography.hazmat.backends.openssl.backend import backend

os_info = platform.freedesktop_os_release()
print(os_info['PRETTY_NAME'], 'CPython', platform.python_version())
print('Python OpenSSL:', ssl.OPENSSL_VERSION)
print('cryptography OpenSSL:', backend.openssl_version_text())
print('Pillow features:', {name: features.version(name) for name in features.get_supported()})
if os_info['ID'] != 'debian':
    raise SystemExit('Expected a Debian image. Review the OS before continuing.')

manifest = subprocess.check_output(
    ['dpkg-query', '-W', '-f=${db:Status-Status}\t${source:Package}\t${source:Version}\n'],
    text=True,
)
debian = {
    ('Debian:' + os_info['VERSION_ID'], name, version)
    for status, name, version in (line.split('\t') for line in manifest.splitlines())
    if status == 'installed'
}
pypi = {('PyPI', dist.metadata['Name'], dist.version) for dist in distributions()}
packages = sorted(debian | pypi)
queries = [dict(package=dict(ecosystem=source, name=name), version=version)
           for source, name, version in packages]
req = Request('https://api.osv.dev/v1/querybatch', json.dumps({'queries': queries}).encode(),
              {'Content-Type': 'application/json'})
with urlopen(req, timeout=30) as response:
    results = json.load(response)['results']

print(f'OSV queried {len(debian)} Debian source packages and {len(pypi)} Python distributions.')
matches = 0
for package, result in zip(packages, results, strict=True):
    if result.get('next_page_token'):
        raise SystemExit('OSV returned a partial result. Review pagination before continuing.')
    if result.get('vulns'):
        matches += 1
        print(*package, *(entry['id'] for entry in result['vulns']))
print(f'OSV found advisory matches for {matches} packages.')
PY
~~~

**Deployed package audit (2026-12-19 local time).** The owner ran the block in the private API Console on Debian 13 (trixie) and CPython `3.14.6`. OSV queried 61 Debian source packages and 29 Python distributions. It returned matches for 25 Debian packages and one PyPI package, `pip` `26.1.2`. The command reached its final summary. Pillow `13.0.0` reported libjpeg-turbo `3.2.0`, libtiff `4.7.2`, WebP `1.6.0`, and a missing optional Tk library. The API's donation photo path uses Pillow's JPEG decoder. Python reported system OpenSSL `3.5.6` and `cryptography` reported separately bundled OpenSSL `4.0.3`.

**Public HTTPS paused for the image security review.** Debian's tracker identifies `2.41-12+deb13u6` as the `glibc` fix for DSA-6693-1. The deployed version is `2.41-12+deb13u3`. For OpenSSL DSA-6682-1 the fix is `3.5.10-1~deb13u1` and the deployed version is `3.5.6-1~deb13u2`. The pip advisory is fixed in `26.2.0`. Pip is invoked during the image build and the dependency check. The application start command invokes Uvicorn. The upstream OpenSSL release history lists security fixes after bundled `4.0.3`. [glibc DSA](https://security-tracker.debian.org/tracker/DSA-6693-1) · [OpenSSL DSA](https://security-tracker.debian.org/tracker/DSA-6682-1) · [pip advisory](https://github.com/advisories/GHSA-qwm4-qh6w-59xr) · [OpenSSL release timeline](https://openssl-library.org/news/timeline/index.html)

**Owner-approved private image refresh (2026-12-19 local time).** The Dockerfile now selects `python:3.14.11-slim-trixie` and pins build-time pip to `26.3.1`. The runtime requirements pin `cryptography` to `51.0.1` for its updated bundled OpenSSL. The prepared temporary upload contains 76 files. Its file list and Git blob comparisons against `dd15a57` confirmed only `backend/Dockerfile` and `backend/requirements.txt` differ. [Official Python image tags](https://github.com/docker-library/official-images/blob/master/library/python) · [cryptography changelog](https://cryptography.io/en/stable/changelog/) · [pip changelog](https://pip.pypa.io/en/stable/news/)

From the new upload folder, link explicitly to the existing **API** service. Confirm **API → Settings → Networking** has no public domain or TCP proxy. After `railway status` confirms **FoodBridge / production / API**, upload the refreshed backend. [Railway link](https://docs.railway.com/cli/link) · [Railway upload](https://docs.railway.com/cli/up)

~~~powershell
railway link --project FoodBridge --environment production --service API
railway status
railway up backend --path-as-root --service API --detach
~~~

**Refreshed deployment evidence (2026-12-19 local time).** The owner provided logs showing Uvicorn PID 1 listening on port `8080` and `replica 1: healthcheck succeeded`. In the refreshed API Console, PID 1 ran as UID `10001`. The installed versions were Python `3.14.11`, pip `26.3.1`, `cryptography` `51.0.1`, `libc6` `2.41-12+deb13u6`, and `libssl3t64` `3.5.10-1~deb13u1`. Python reported OpenSSL `3.5.10` and `cryptography` reported its bundled OpenSSL `4.1.1`. `pip check` reported no broken requirements and the private readiness probe returned `{"status":"ok"}`. The two Debian versions meet the fixed releases for DSA-6693-1 and DSA-6682-1.

**Refreshed advisory scan (2026-12-19 local time).** OSV queried 61 Debian source packages and 29 Python distributions. It reported matches for 19 Debian source packages and zero PyPI packages, down from 25 Debian packages and one PyPI package. DSA-6693-1, DSA-6682-1 and the pip advisory were absent from the new results. The native inventory reported Pillow `13.0.0` and libjpeg-turbo `3.2.0`.

**Remaining Debian findings.** Comparing the 19 matched source versions to Debian's trixie and trixie-security versions identified `shadow` as the remaining package with a newer trixie security update. The installed source version is `1:4.17.4-2` and trixie-security offers `1:4.17.5-0+deb13u1` for DSA-6661-1 and DSA-6714-1. These advisories concern local OS account utilities. Use the binary inventory below to identify the installed components before proposing a targeted image update. Debian lists the two remaining OpenSSL matches as postponed. They concern DTLS and base64 encoding at extreme buffer lengths. The API runs Uvicorn over HTTP behind Railway's HTTPS edge, with bounded request bodies. Its hosted database connections use PyMySQL. [Debian shadow tracker](https://security-tracker.debian.org/tracker/source-package/shadow) · [DSA-6714-1](https://security-tracker.debian.org/tracker/DSA-6714-1) · [OpenSSL CVE-2026-121481](https://security-tracker.debian.org/tracker/CVE-2026-121481) · [OpenSSL CVE-2026-95690](https://security-tracker.debian.org/tracker/CVE-2026-95690)

~~~sh
dpkg-query -W -f='${db:Status-Status}\t${source:Package}\t${binary:Package}\t${Version}\n' | awk '$1 == "installed" && $2 == "shadow" {print $3, $4}'
~~~

**Owner-approved `shadow` update (2026-12-19 local time).** The owner confirmed the API image includes `login.defs` and `passwd`, both at `1:4.17.4-2`, and approved upgrading these packages during the private image build. The Dockerfile now upgrades the two installed packages and requires `1:4.17.5-0+deb13u1` or later for both. The new upload contains 76 files. Compared with the previous private upload, only `backend/Dockerfile` differs. Compared with `dd15a57`, only the approved Dockerfile and dependency changes are present. Upload to the existing private API service using the link, status and upload commands above. The rebuild and runtime verification are pending. [Debian login.defs](https://packages.debian.org/trixie/login.defs) · [Debian passwd](https://packages.debian.org/trixie/passwd)

The owner successfully linked the upload folder to FoodBridge / production / API, then PowerShell failed to resolve the `railway` command. On the owner's Windows setup the installed native executable reports Railway `5.91.0` when called directly. From the already linked upload folder, use its full path for status and the private upload if the command lookup fails.

~~~powershell
$fbRailway = 'C:\Users\amitg\AppData\Local\Author Software\nvm\installs\v24.22.3\node_modules\@railway\cli\bin\railway.exe'
& $fbRailway --version
& $fbRailway status
& $fbRailway up backend --path-as-root --service API --detach
~~~

**Startup after the `shadow` update (2026-12-19 local time).** The owner supplied logs showing an initial connection refusal while the replica booted. Uvicorn then listened on port `8080` and Railway reported `replica 1: healthcheck succeeded`. Confirm the new deployment is Active and run these commands in its private **API → Console**.

~~~sh
dpkg-query -W -f='${Package}\t${Version}\n' login.defs passwd
grep '^Uid:' /proc/1/status
python -m pip check
python -c 'import os, urllib.request as u; request = u.Request("http://127.0.0.1:" + os.environ["PORT"] + "/api/v1/ready", headers={"Host": "healthcheck.railway.app"}); print(u.urlopen(request, timeout=10).read().decode())'
~~~

Expect `1:4.17.5-0+deb13u1` or newer for both packages, UID `10001`, `No broken requirements found.` and `{"status":"ok"}`. Repeat the vulnerability audit after these checks pass.

**Runtime verification after the `shadow` update (2026-12-19 local time).** The owner confirmed `login.defs` and `passwd` both at `1:4.17.5-0+deb13u1`, process UID `10001`, `No broken requirements found.` from `pip check`, and a successful private readiness response of `{"status":"ok"}`. The Railway Deployments tab showed the same replica's deployment as Active. The API Settings page showed no public domain or TCP proxy before the HTTPS step.

If the console truncates the multi-line paste, cancel it with Ctrl+C. Save the audit block's Python body to `foodbridge-osv-audit.py` and use the signed-in API Console's file browser to upload it into `/tmp`. Then run `python /tmp/foodbridge-osv-audit.py` in the same API Console. This runs the same audit from a temporary file. [Railway console file browser](https://railway.com/changelog/2026-05-29-cli-volumes)

The following full runtime check was used for the first image refresh. It also applies when a later deployment needs version or readiness diagnosis.

~~~sh
grep '^Uid:' /proc/1/status
python --version
python -m pip --version
python -m pip check
dpkg-query -W -f='${Package}\t${Version}\n' libc6 libssl3t64
python -c 'import ssl, cryptography; from cryptography.hazmat.backends.openssl.backend import backend; print("cryptography:", cryptography.__version__); print("Python OpenSSL:", ssl.OPENSSL_VERSION); print("cryptography OpenSSL:", backend.openssl_version_text())'
python -c 'import os,urllib.request as u; r=u.Request("http://127.0.0.1:"+os.environ["PORT"]+"/api/v1/ready",headers={"Host":"healthcheck.railway.app"}); print(u.urlopen(r,timeout=10).read().decode())'
~~~

Expect UID `10001`, Python `3.14.11`, pip `26.3.1`, `cryptography` `51.0.1`, a clean `pip check`, and `{"status":"ok"}` from private readiness. Check that `libc6` and `libssl3t64` meet the Debian security versions above. Review remaining advisory matches and bundled libraries before generating a public domain.

**Final private image advisory review (2026-12-19 local time).** The uploaded temporary audit script queried 61 Debian source packages and 29 Python distributions in the running private API. OSV returned matches for 19 Debian packages and zero PyPI packages. DSA-6661-1, DSA-6714-1 and their two matched 2026 CVEs cleared. The count stayed at 19 because `shadow` still matches two older advisories for local login logging or subordinate user IDs. The deployed version matches the patched trixie-security release. The remaining Debian matched versions were compared with the versions available for trixie and trixie-security. No newer version was identified for those packages. [Debian shadow tracker](https://security-tracker.debian.org/tracker/source-package/shadow) · [CVE-2007-5686](https://security-tracker.debian.org/tracker/CVE-2007-5686) · [CVE-2024-56433](https://security-tracker.debian.org/tracker/CVE-2024-56433)

**Disposition for synthetic showcase acceptance.** Uvicorn runs as UID `10001` over HTTP behind the Railway HTTPS edge. The app authenticates with FoodBridge accounts stored in MySQL. The two postponed OpenSSL findings concern DTLS and extreme-size base64 input. The API uses HTTPS for outbound place lookups and bounds inbound request bodies. The observed Pillow wheel reports libjpeg-turbo `3.2.0`. The reviewed upstream PNG-loading advisory uses the TurboJPEG loader, and the API uses Pillow for bounded JPEG input and full-image decoding. The other reported native libraries remain part of routine dependency maintenance. The remaining advisory matches are recorded as residual findings for the portfolio environment. [Railway HTTPS edge](https://docs.railway.com/networking/public-networking/specs-and-limits) · [libjpeg-turbo 3.2.1 notes](https://github.com/libjpeg-turbo/libjpeg-turbo/releases/tag/3.2.1)

### Pre-publication resource baseline

The Railway dashboard showed the API Online, MySQL Online and Migration Completed. Chart tooltips supplied the following samples on 2026-12-19 local time. The Trial menu showed $4.98 and 29 days remaining.

| Service | Local time | CPU | Memory | Attached volume used |
| --- | --- | --- | --- | --- |
| API | 02:46 | 0.00379 vCPU | 175 MB | No volume |
| MySQL | 02:51 | 0.00734 vCPU | 246 MB | 168 MB |

These samples fit the published recurring Free ceilings of 1 vCPU and 0.5 GB RAM per service plus a 0.5 GB volume. The workspace is on Trial. Railway documents $5 in recurring monthly Free usage credit. Measure workload peaks, sleep and wake behavior, and storage growth during acceptance. Verify persistence and actual consumption again after the eventual Free transition. [Railway Free plan](https://docs.railway.com/pricing/free-plan)

### Enable HTTPS for the API

On **API → Settings → Networking → Public networking**, click **Generate Domain**. If Railway asks for a target port, use `8080`, which the active Uvicorn logs confirmed. In **API → Variables** replace `FOODBRIDGE_PUBLIC_HOST` with the generated bare hostname. Review and deploy the API changes. Keep MySQL private and verify the API deployment is Active before testing its HTTPS edge. [Railway public networking](https://docs.railway.com/networking/public-networking) · [Railway staged changes](https://docs.railway.com/deployments/staged-changes)

~~~powershell
$fbPublicHost = (Read-Host 'Paste the Railway hostname without https://').Trim().ToLowerInvariant()
if ($fbPublicHost -notmatch '^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.up\.railway\.app$') { throw 'Expected the generated Railway hostname.' }
$fbApi = "https://$fbPublicHost/api/v1"
$fbHealth = Invoke-WebRequest -UseBasicParsing -Uri "$fbApi/health" -TimeoutSec 30 -ErrorAction Stop
"Health $($fbHealth.StatusCode) $($fbHealth.Content)"
$fbReady = Invoke-WebRequest -UseBasicParsing -Uri "$fbApi/ready" -TimeoutSec 30 -ErrorAction Stop
"Readiness $($fbReady.StatusCode) $($fbReady.Content)"
~~~

Both health routes should return `{"status":"ok"}`. Readiness requires the live database identity, current schema and distinct auth/OTP configuration. For a timeout or 503, check the effective source root, listening port, hostname, private DNS, DB grants and Alembic status. The Railway probe uses `healthcheck.railway.app`. The public HTTPS edge supplies the HTTPS indication for the configured hostname. Keep the API reachable only via Railway's HTTPS edge for public traffic. Uvicorn ignores forwarded client identities. Hosted registration, sign-in, refresh and logout have shared in-memory quotas and retain the existing account and OTP protections. Hosted ingress does not serve API documentation or local fixture endpoints. [Public networking](https://docs.railway.com/networking/public-networking/specs-and-limits) · [Railway SSH](https://docs.railway.com/cli/ssh)

**Public HTTPS verification passed (2026-12-19 local time).** The owner applied the Railway-generated `api-production-26378186.up.railway.app` hostname to `FOODBRIDGE_PUBLIC_HOST`. In Windows PowerShell, both `/api/v1/health` and `/api/v1/ready` returned HTTP `200` with `{"status":"ok"}` over HTTPS. The first hosted workflow acceptance check follows below.

## 5. Operate and accept the portfolio demo

Use one API replica and worker. Hosted connections close when returned. Authenticated activity triggers bounded post-response cleanup at most once per minute. Workflow checks enforce deadlines and expiry even after sleep. Expect cold-start delay or a transient 502. Retry a read or sign-in manually after a brief wait. For an interrupted mutation, check the app's existing recovery state before submitting again. Monitor memory, disk, signup, photos and credit. If credit is exhausted, wait for the next cycle and check service recovery. A client can consume the shared quota temporarily, and throttles reset on process restart. Email ownership, account recovery and stronger long-term abuse controls remain outside this portfolio milestone. Assess signup and storage abuse before wider distribution.

Verify which backup features the Free dashboard offers. Keep an encrypted off-platform logical backup and test restoration into an isolated target. From the private MySQL Linux shell, use `mysqldump --single-transaction --no-tablespaces --user=root --password foodbridge_showcase > /tmp/foodbridge-showcase.sql`. Retrieve it over authorised SFTP, verify checksum and a disposable restore, then remove the temporary dump. Keep the signing key separately. [Backups](https://docs.railway.com/volumes/backups) · [Railway SFTP](https://docs.railway.com/cli/ssh)

Record Pass/Fail, deployment commit, DB version and revision, device and Android version, and non-sensitive evidence. See the [D4 acceptance record](#d4-acceptance-on-railway-trial) for the hosted Expo Go walkthrough. Standalone APK acceptance is tracked in D5.

For the hosted workflow check on the existing Android phone, start Expo Go against the public API with a process-scoped URL. The following PowerShell setup uses a separate Metro port for this check. The app downloads the JavaScript bundle via USB, then talks to the hosted API over HTTPS.

~~~powershell
Set-Location -LiteralPath 'C:\Users\amitg\Projects\FoodBridge\mobile' -ErrorAction Stop
$fbAdb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
& $fbAdb devices
& $fbAdb -d reverse tcp:8082 tcp:8082
$env:EXPO_PUBLIC_API_BASE_URL = 'https://api-production-26378186.up.railway.app/api/v1'
npm exec -- expo start --go --localhost --port 8082 --clear
~~~

Open `exp://127.0.0.1:8082` in Expo Go. Create a fictional donor and recipient with separate private passwords. Verify the registration confirmation and first sign-in for each role, then complete organisation onboarding and recipient approval in the following checks. Reserve standalone APK checks for D5.

**Hosted Android auth transition (2026-12-19 local time).** The owner reported a blank screen after sign-in, successful session restoration to Home after a full Metro reload, and a blank screen again on sign-out. Expo issue 55445 documents the same runtime pattern on Android when `Stack.Protected` falls back to an index that uses `Redirect`. The owner approved a fix to the mobile entry screen. It uses a focus-state-driven navigation effect, renders a loading state during the transition, and retains the existing route guards and pinned Expo versions. The regression test covers session restoration and both auth transitions, including a return to the entry screen after focus changes. All 143 mobile tests passed. Physical retest is pending. [Expo Router issue 55445](https://github.com/expo/expo/issues/55445) · [Expo focus handling](https://docs.expo.dev/router/reference/focus-handling/)

**Expo Go retest passed (2026-12-19 local time).** The owner confirmed that sign-in reached the app while Metro was still running and that **Profile → Sign out** returned directly to Sign in without pressing `r`. Continue with fictional donor profile and recipient organisation setup. Confirm locations in the same city, check that the donor can open **Post food**, and record that the recipient remains pending with **Browse food** disabled before approving the recipient.

**Hosted onboarding and administrator approval passed (2026-12-19 local time).** The owner confirmed the synthetic donor can open **Post food**. Before approval, the synthetic recipient showed **Pending approval** with **Browse food** disabled. The owner approved the recipient through the hosted Administrator verification queue, confirmed the request left the queue, and signed back in as the recipient to verify that Browse opens. Donation publication and discovery checks follow.

**Hosted publication, discovery and first reservation passed (2026-12-19 local time).** The owner confirmed both synthetic listings appeared, the multi-item listing displayed its photo, the other listing worked without a photo, the meal type filter worked, and Browse showed only the approximate area before reservation. The recipient reserved the full two-item donation and **View pickup** showed both items and the pickup location. Browse showed only the unreserved snack pack after the reservation. The active reservation is the fixture for the handover check.

**Hosted handover passed (2026-12-19 local time).** The owner confirmed that the first code expired, a single incorrect code was rejected, and the correct replacement code confirmed the pickup. Both accounts showed one confirmed pickup and one completed handover. For the next check, reserve the fictional snack pack, verify the donor cannot edit or cancel it during the active reservation, then cancel the pickup as the recipient and check that the listing returns to Browse and exact pickup details are hidden in history.

**Hosted donor lock, release and second-recipient check passed (2026-12-19 local time).** The owner confirmed that the donor could not edit or cancel the reserved snack pack, the original recipient cancelled the pickup, Browse showed the listing again, and the completed count stayed at one. The owner then confirmed that the second verified fictional recipient could not see the held listing and could reserve it and see the pickup location after release. Keep the second recipient's active snack-pack reservation as the marker for the hosted persistence check.

**Hosted persistence after API redeploy passed (2026-12-19 local time).** Railway showed deployment `7ece71e8` Active after the owner redeployed the API. The owner confirmed both public HTTPS probes returned `ok`, the snack pack remained active in recipient B's **Pickups**, and the donor still showed one confirmed pickup with the completed two-item handover in **History**. The original local acceptance covers the detailed workflow cases in [Checkpoint 5](SHOWCASE_CHECKPOINT_5.md). Database restore and serverless sleep and wake are separate checks. [Railway deployment actions](https://docs.railway.com/deployments/deployment-actions)

**Approved pre-D5 app refinements.** Registration asks for the organisation name once. The setup confirmation reuses the account's registered name and Profile shows the saved organisation name separately from the optional contact name. Owners can explicitly open the name editor. The Location screen saves the selected pin without asking for a label. New locations use the internal label `Primary location`, and pin updates reuse the saved label. The Home activity badge says **active pickups** and the available-donation count remains separate. The app uses the existing registration, organisation, location and Home API contracts. [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix) rows **2–4, 8, 10–11, 26 and 28** apply.

Profile shows one **Email address** under **Name and contact info**. It defaults to the signed-in account's registered email. An organisation contact email overrides that default when the owner sets one.

All 148 mobile regression tests, TypeScript, and ESLint passed. On 2026-12-19, the owner confirmed the pre-D5 Expo Go retest against the hosted API on physical Android 13. A fresh fictional donor entered the organisation name once at registration, and setup reused it. The location pin saved without a location-name field. Profile showed the organisation name and a single **Email address** defaulting to the registered email, including in the contact editor. Home displayed **0 active pickups**. The signed APK still requires its own D5 device acceptance.

- Verify health/readiness, donor and recipient registration and sign-in, organisation onboarding, pin and search, and recipient-only admin approval.
- Post several items with a fictional photo, then repeat without a photo. Check both discovery directions, filters and coarse public projections.
- Check whole-donation reservation, competing and duplicate reservations, donor cancellation constraints, recipient release and expiry.
- Issue OTP as donor, check privacy, retention, expiry and incorrect entry, then complete pickup exactly once. Check Home counts and History for both parties.
- Edit profile contacts. Check authorised phone consent and directions, and denial of exact pickup details to unrelated organisations.
- Let services sleep, then verify cold-start and auth recovery. Redeploy and verify hosted records persist.
- During D5, install the signed APK and repeat the workflow on physical Android using mobile data with Expo Go and Metro closed and USB disconnected.

## 6. Card-free maps and Android build

The owner approved MapLibre React Native with OpenFreeMap for the signed D5 APK after the isolated test passed on physical Android 13. Use the tested Liberty basemap with OpenFreeMap, OpenMapTiles and OpenStreetMap attribution. OpenFreeMap serves public tiles without an API key or billing account and offers the service as-is. MapLibre requires a native build and its Expo plugin. The existing Expo Go workflow uses its bundled Google Maps SDK. External Google Maps directions links are separate. Photon remains the backend's independent geocoder. Its public endpoint is best-effort and can throttle, so retain pin selection during an outage. [MapLibre Expo setup](https://maplibre.org/maplibre-react-native/docs/setup/expo/) · [OpenFreeMap](https://openfreemap.org/) · [OpenFreeMap terms](https://openfreemap.org/tos/) · [Photon](https://github.com/komoot/photon)

Review the deferred mobile dependency maintenance before preparing the release. Package the approved map renderer and set `EXPO_PUBLIC_API_BASE_URL=https://<generated-host>/api/v1`. Keep the release HTTPS URL validation and configure the D5 build for keyless tiles. Use the verified Windows-native build path, preserve package `com.amitg21.foodbridge`, and use the owner's signing key. Check the APK via `apksigner verify --print-certs <apk>` and PowerShell `Get-FileHash -Algorithm SHA256 <apk>`. [Hosted Android plan](ANDROID_APK_HOSTED_PLAN.md)

### D5 isolated map trial (2026-12-19)

The owner approved a Windows-native trial of MapLibre React Native `11.5.2` with OpenFreeMap's Liberty style. The trial lives at `C:\workspace\fb-map-d5` and uses the application ID `com.amitg21.foodbridge.maptest` with the display name **FoodBridge Map Test**. It copies the current tracked mobile sources, holds the Expo and Router pins, and replaces the shared map component only in the trial copy. Build it with `:app:assembleRelease` to embed the JavaScript bundle and use the Expo template's debug signing configuration. [MapLibre releases](https://github.com/maplibre/maplibre-react-native/releases) · [OpenFreeMap styles](https://openfreemap.org/quick_start/)

Offline verification passed 152 mobile tests, including mock MapLibre coordinate, marker and retry events and the separate application ID guard. In the owner's PowerShell, `npm install` finished with no advisories reported, TypeScript and ESLint passed, and Expo generated the Android project. The first Gradle run installed NDK `27.1.12297006`, Build-Tools `37.0.0` and CMake `3.22.1`. Metro produced the release bundle and MapLibre reached Kotlin compilation. Gradle stopped after 48m 59s when the Maven Central download of `com.vanniktech:android-image-cropper:4.7.0` timed out during `:app:checkReleaseDuplicateClasses`. The SDK packages and dependency metadata are present, and the APK has yet to be built. Retry incrementally with a 120-second Gradle HTTP read timeout. APK installation and Android map acceptance are pending.

The incremental retry passed dependency resolution and then stopped in `:app:buildCMakeRelWithDebInfo[arm64-v8a]` because the generated Gesture Handler object path exceeded the bundled Windows Ninja limit. The isolated `android/app/build.gradle` sets `CMAKE_OBJECT_PATH_MAX=255` so CMake shortens object paths. Regenerating the build produced 67 object paths with a maximum length of 253 characters. The direct CMake rerun compiled and linked all 71 steps, including the previously failing Gesture Handler file and `libappmodules.so`. The agent shell cannot acquire the Gradle wrapper lock outside the workspace. Run the full `:app:assembleRelease` task in the owner's normal PowerShell to finish packaging and verify the APK before installing it. [CMake object-path limit](https://cmake.org/cmake/help/v3.22/variable/CMAKE_OBJECT_PATH_MAX.html) · [Expo Windows troubleshooting](https://docs.expo.dev/troubleshooting/windows-long-paths/)

The owner's final Gradle retry passed in 2m 35s and produced the 42,899,666-byte `android/app/build/outputs/apk/release/app-release.apk`. `apksigner verify` passed and `aapt` reported **FoodBridge Map Test**, package `com.amitg21.foodbridge.maptest`, ABI `arm64-v8a`. Its SHA-256 is `4b0f0b4290d26bda402c72b6cb97d04d8f0e273ce295990a83ef74a7175d868e`. Both ADB streamed install attempts returned `INSTALL_FAILED_USER_RESTRICTED: Install canceled by user`. After receiving instructions for opening the existing APK through the Android package installer, the owner confirmed that installation succeeded. Device map acceptance is pending.

The phone trial covers saved-location map rendering, pan and zoom, search marker selection, tap and drag placement, coarse discovery marker selection, and attribution. Use an existing fictional donor and cancel any proposed pin changes. The trial-only **Map test markers** screen provides two synthetic points when no hosted discovery results are available. The trial covers requirements matrix rows **4, 8–11, 30, 34 and 37**. [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

The owner confirmed that the first MapLibre APK signed in successfully, rendered the saved map, supported initial pan and zoom, and showed both required attribution credits. Place search recentered and tapping an empty spot moved the pin. After search, map gestures and pin dragging failed. Discovery and sample markers did not respond to taps, and a search marker briefly appeared outside the map during scrolling. The isolated revision keeps the map mounted across search requests, enables native pan and zoom explicitly, and draws search and discovery markers as pressable MapLibre circle layers within the clipped viewport. It retains native dragging for the larger selected location pin and uses the same coordinate precision for the search marker and the chosen point. All 153 trial tests, TypeScript, and ESLint passed. Retest the reported map gestures, marker selection and clipping on the phone using APK version code `5`.

The isolated revision built successfully offline in 5m 35s. The 42,901,002-byte APK passed signature, package ID, version code `5`, and `arm64-v8a` checks. The embedded bundle contains the revised map layer and the existing Railway HTTPS endpoint. The revised APK's SHA-256 is `4775a608e738aca1979b3abd2b06a4577901f9e6786f6e98ac18644216f31bdf`.

**Physical Android retest passed (2026-12-19).** The owner confirmed all three checks in the revised APK passed. Pan and pinch continued after search and the markers stayed within the map while scrolling. Search marker selection, tap-to-place, and long-press dragging moved the location pin. Recipient discovery and the sample map both highlighted the selected marker and showed the matching area. The owner subsequently approved adopting this renderer for the signed D5 APK.

### D5.1 Release dependency and configuration preflight

The owner authorized the card-free MapLibre/OpenFreeMap release and requested the signed build and device test one stage at a time. The release workspace is `C:\workspace\fb-d5`. It uses the current tracked mobile source on `develop` with the accepted MapLibre component and search picker from the phone trial. It uses the `FoodBridge` launcher name, package `com.amitg21.foodbridge`, version name `0.4.0` and Android version code `5`. The package and hosted HTTPS API guards passed nine targeted tests. The trial-only route is absent. The existing FoodBridge signing keystore is present under the Git-ignored private signing directory.

**Passed in the owner's Windows PowerShell.** The release lockfile resolves both affected `minimatch` overrides to `11.0.14` and the patch's transitive `@isaacs/nonrecursive-glob-match` to `1.1.9`. These were the only package changes from the tested map trial. Expo `58.1.3`, Expo Router `58.1.0` and MapLibre React Native `11.5.2` stayed pinned. npm reported zero vulnerabilities, TypeScript and ESLint passed, all 153 mobile tests passed, and the resolved Expo config matched the release ID and version code. This preflight covers requirements matrix rows **4, 8–11, 30, 34 and 37**. [Maintainer advisory](https://github.com/isaacs/minimatch/security/advisories/GHSA-x3pc-7mcg-p4r2) · [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

### D5.2 Native release build

**Build and signing passed.** Expo prebuild generated the Android project in `C:\workspace\fb-d5`. The generated app Gradle config uses the trial's Windows CMake object path limit of 255 and produces an unsigned release for separate signing. Gradle `:app:assembleRelease --offline -PreactNativeArchitectures=arm64-v8a` succeeded in 11m 01s with the locked mobile dependencies and the Railway HTTPS URL. The APK contains the embedded JavaScript bundle, MapLibre's ARM64 library and the OpenFreeMap style. It has the `com.amitg21.foodbridge` package, version name `0.4.0`, version code `5`, and the approved Android permission restrictions. `zipalign -c -P 16 4` passed before and after signing. `apksigner` verified one signer and both v2 and v3 schemes. The signer matched the owner's FoodBridge certificate SHA-256 `a46e76b879be1c965fed42234963f17c5dd4e4cef18742d6c05ab32749edf0a2`.

The signed artifact is `C:\workspace\fb-d5\FoodBridge-D5-arm64.apk` (42,995,733 bytes). Its SHA-256 is `4c41e98b3afb1aac6bf20149757c1076f3709a40f19631ec8e156849c9f4220a`.

### D5.3 Standalone launch on mobile data

**Passed on physical Android 13 (2026-12-19).** The owner confirmed that the signed APK installed and launched from the app icon, the existing fictional donor could sign in over mobile data, and the saved map pin and map tiles loaded. USB was disconnected and the app ran independently of Expo Go and Metro for this check.

### D5.4 Signed APK workflow

**Defect in Android version code 5.** The owner reported that **Available for pickup until** could not open on physical Android. The date/time adapter uses the community picker that Expo Go includes. The standalone package omitted that dependency and could not register the Android calendar or clock modules. Both mobile lockfiles now include the SDK 58-matched `@react-native-community/datetimepicker@9.2.1`. The app retains the existing local-time validation and shows a retry message in both environments. [Expo SDK 58 date and time picker](https://docs.expo.dev/versions/v58.0.0/sdk/date-time-picker/)

**Version code 6 build and signing passed.** Source tests passed 149/149 and release-copy tests passed 154/154, with TypeScript and ESLint passing in both. The owner's release-copy npm audit reported zero vulnerabilities. Gradle's ARM64 release build passed in 4m 42s. The isolated `android/offline-material.init.gradle` uses cached Material Components `1.13.0` and AndroidX Transition `1.6.0`, and aligns AndroidX Fragment to `1.8.9` as requested by `react-native-screens`. For that offline build, pass `--init-script .\offline-material.init.gradle` to Gradle from the release Android directory.

`C:\workspace\fb-d5\FoodBridge-D5-arm64-v6.apk` is 43,044,885 bytes with SHA-256 `8d19bbe0793ffe1e214fb672528d650fcbeeeb159dc9d4d791d9665da15593d7`. The APK contains `RNCDatePicker`, `RNCTimePicker`, the embedded JS bundle, and the ARM64 MapLibre library. The package remains `com.amitg21.foodbridge` with version name `0.4.0` and the same manifest permissions. Alignment passed, and APK signature schemes v2 and v3 verified with the same FoodBridge signing certificate as version code 5.

**Version code 6 device retest (2026-12-20).** The owner confirmed the date and time picker worked. Posting stopped before dispatch with **Secure operation keys are unavailable on this device.** The standalone APK had no `ExpoCrypto` module. The same native UUID generator supplies request IDs for donation and reservation changes, location saves, administrator review, and handover code operations. The repair packages the SDK 58-matched `expo-crypto@58.0.9` in version code `7` and retains native UUID generation and the pre-dispatch failure check. The version code 6 APK inspection found both calendar and clock modules, SecureStore, photo picker, photo manipulator, and MapLibre. [Expo SDK 58 Crypto](https://docs.expo.dev/versions/v58.0.0/sdk/crypto/)

**Consolidated release audit (2026-12-20).** Traced all 22 routes across 70 application source files in `C:\workspace\fb-d5`. Local imports resolved and the installed package tree matched the declarations. Compared the two direct native lookups with generated Expo and React Native registrations and the signed APK. The date and time modules are packaged. ExpoCrypto is the only missing native module identified. The existing Android toolchain is present. Keep using the prepared MapLibre release source for this build. The repository's Expo Go source uses the original map renderer.

| Requirements matrix rows | Checks performed before the next build |
| --- | --- |
| 2–4, 32 | Matched account, contact, location and verification calls to their API routes. Verified SecureStore, Router, linking, navigation and fonts in the APK. Reuse the fictional accounts for device acceptance. |
| 8, 10–11, 13–14, 17 | Verified the MapLibre ARM64 library, OpenFreeMap URL and Railway HTTPS URL in the APK. Matched place search, discovery and directions to the hosted contracts. Discovery and active pickups have different location responses. |
| 15–19, 26, 28 | Matched donation, reservation, cancellation, handover code and Home requests to their API routes. Verified date/time and photo native modules. ExpoCrypto is required before the affected writes can dispatch. |
| 34, 36–37 | All 154 release-copy mobile tests, TypeScript, ESLint and 19 local hosted-configuration tests passed. Version code 6 passed ARM64, package identity, signature and alignment checks. Repeat the full native inventory and package checks on the signed update before the phone walkthrough. |

From regular Windows PowerShell in `C:\workspace\fb-d5`, install `expo-crypto@58.0.9` with `npm install --save-exact --cache 'C:\workspace\fb-d5-npm-cache' 'expo-crypto@58.0.9'`. Check that the existing Railway `/api/v1/health` and `/api/v1/ready` endpoints both return `status: ok`. This audit could only verify the local hosted contract tests because the build shell could not resolve the Railway host. No newer APK was produced during the audit. [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

**Version code 7 ready for physical acceptance (2026-12-20).** The owner installed `expo-crypto@58.0.9` in the release copy, npm reported zero vulnerabilities, and Railway health and readiness returned `ok`. The source and release lockfiles now pin Expo Crypto. The new packaging regression verifies that it remains a direct dependency at the SDK-matched version. Source tests passed 150/150 and release-copy tests passed 155/155. TypeScript and ESLint passed in both copies. The offline ARM64 Gradle build passed in 3m 36s using the same cached Android library constraints as version code 6.

`C:\workspace\fb-d5\FoodBridge-D5-arm64-v7.apk` is 43,061,269 bytes with SHA-256 `7f5e16cca1425700b18119ad1f81403293ef18c022120f2d1d4941f70d13af36`. The APK inventory check found ExpoCrypto, both date/time modules, SecureStore, photo picker and manipulation, font and linking modules, navigation modules, Hermes, and MapLibre. The embedded bundle contains the approved Railway HTTPS URL and OpenFreeMap style. The trial marker route is absent. Package `com.amitg21.foodbridge`, version name `0.4.0`, ARM64 ABI, and the existing manifest permissions were verified. Alignment and APK signature schemes v2 and v3 passed with the same FoodBridge signing certificate as the installed version.

**Physical acceptance passed (2026-12-20).** The owner reported all checks passed on physical Android 13 with signed version code `7` over mobile data. The donor exercised hosted place search, cancelled the location edit, and posted one fictional multi-item donation with a photo and future deadline. The approved recipient found the approximate area in Browse, reserved the whole donation, and could see the pickup location on the active pickup. The donor issued the handover code and the recipient confirmed pickup. Both accounts showed the completion in history and the **Confirmed pickups** count increased by one on each. Earlier negative cases and backend access boundaries are recorded in the D4 evidence.

### D5 acceptance and local delivery

**D5 closed on 2026-12-20.** The accepted deliverable is `FoodBridge-D5-arm64-v7.apk` in `C:\workspace\fb-d5`, package `com.amitg21.foodbridge`, version name `0.4.0`, Android version code `7`, and ABI `arm64-v8a`. At closure, APK signature schemes v2 and v3, alignment and the recorded SHA-256 all reverified. The checksum is `7f5e16cca1425700b18119ad1f81403293ef18c022120f2d1d4941f70d13af36`. The accepted evidence covers matrix rows **2–4, 8, 10–11, 13–19, 26, 28, 32 and 34–37**. [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

For local installation, copy the APK to **Downloads** on an ARM64 Android phone, open it in **Files**, and choose **Install** or **Update**. Open **FoodBridge** from the launcher and sign in with the fictional donor or approved recipient account supplied privately by the owner. Use the existing Railway HTTPS backend and fictional data for demonstrations. The accepted APK uses the MapLibre release workspace. Public release attachment and external credential sharing require separate owner approval.

## D1–D3 preparation record

Initial baseline on 2026-12-18 was `develop` at `9cfba0f`, matching the local tracking ref for `origin/develop`. Local `main` and the peeled `v0.4.0` tag were at `d6ccd03`. The initial working tree had 12 modified tracked files and one untracked file:

- Existing tracked changes in `AGENTS.md`, `README.md`, `ROADMAP.md`, `docs/API.md`, `docs/ARCHITECTURE.md`, `docs/CHECKPOINT_5_HANDOFF.md`, `docs/DATABASE.md`, `docs/DECISIONS.md`, `docs/FOODBRIDGE_VISION_PROPOSAL.md`, `docs/PROJECT_SPEC.md`, `docs/SHOWCASE_CHECKPOINT_5.md` and `mobile/app.json`.
- Existing untracked `docs/ANDROID_APK_HOSTED_PLAN.md`. Deployment preparation updates relevant sections of this plan and the active docs. The historical acceptance changes and Android version metadata are preserved.

The audit confirmed loopback-only activation of the active showcase, local-only Alembic and admin commands, periodic local DB activity, and a standalone Google Maps key requirement. Hosted preparation is scoped to the active APK contract and keeps recipient verification and object-level authorisation. The standalone config adds a public HTTPS host check. Backend image preparation uses a Dockerfile with a narrow source context and manual Railway settings.

Deployment-specific files:

- New: `backend/Dockerfile`, `backend/.dockerignore`, `backend/app/cli/migrate_showcase.py`, `backend/tests/test_hosted_showcase.py`, `mobile/tests/android-release-config.test.mjs` and this runbook.
- Backend edits: `backend/alembic/env.py`, `backend/app/main.py`, `backend/app/core/config.py`, `backend/app/core/database.py`, `backend/app/services/maintenance.py`, `backend/app/cli/create_admin.py`, and `backend/app/api/v1/{__init__,auth,donations,geography,home,organisations,ready,reservations}.py`.
- Config and docs edits: `.env.example`, `.gitignore`, `mobile/app.config.js`, `AGENTS.md`, `README.md`, `ROADMAP.md`, and `docs/{ANDROID_APK_HOSTED_PLAN,API,ARCHITECTURE,DATABASE,DECISIONS,PROJECT_SPEC}.md`.

## D3 local acceptance

The owner confirmed the full Windows results on 2026-12-18. This supersedes the earlier sandbox-limited runs of 443 backend and 128 mobile tests. The tested mobile manifest and lockfile use Expo `58.1.3` and Expo Router `58.1.0`.

| Check | Owner-confirmed result |
| --- | --- |
| Backend regression | 740/740 passed with native Windows MySQL. |
| Ruff and Python dependency consistency | Lint, formatting and `pip check` passed. |
| Alembic | Local test database and source head both `0013`. |
| Locked mobile installation | `npm ci` succeeded and reported zero vulnerabilities at the time of the run. |
| Mobile regression | 143/143 passed. TypeScript and ESLint passed. |
| Git diff | `git diff --check` passed. |

### Expo patch recommendation

Keep both tested pins for D3. Expo `58.1.4` updates Worklets, Metro/CLI related dependencies and the web entry point. Expo Router `58.1.1` raises its `expo-server` dependency to `58.1.2`, which adjusts origin handling in the Node and Express adapters. FoodBridge's Android app connects to FastAPI and deploys no Expo Server adapters. Neither change is required for D4. Consider the compatible patches in a separate approved mobile dependency change before the APK build. Review the lock diff and rerun `npm ci`, `npx expo install --check`, TypeScript, ESLint, the mobile regression and a physical Android smoke test. [Expo SDK 58 changes](https://github.com/expo/expo/blob/sdk-58/packages/expo/CHANGELOG.md) · [Expo Router SDK 58 changes](https://github.com/expo/expo/blob/sdk-58/packages/expo-router/CHANGELOG.md) · [Expo Server changes](https://github.com/expo/expo/blob/sdk-58/packages/expo-server/CHANGELOG.md)

### Dependency advisory review

Manual review compared the dependency files with published affected and fixed ranges on 2026-12-18. The earlier npm result is a snapshot and `pip check` checks package compatibility.

| Area | Finding and disposition |
| --- | --- |
| Python HTTP and auth | Reviewed Uvicorn `0.54.0`, Starlette `1.10.0`, h11 `0.16.0`, and PyJWT `2.15.1` against published response handling, form/host handling, HTTP parsing and JWT advisories. The pins are outside the affected ranges reviewed. FastAPI add-ons returned by the search are separate packages. [Uvicorn](https://github.com/advisories/GHSA-f97h-2pfx-f59f) · [Starlette forms](https://github.com/advisories/GHSA-82w8-qh3p-5jfq) · [Starlette host](https://github.com/advisories/GHSA-86qp-5c8j-p5mr) · [h11](https://github.com/advisories/GHSA-vqfr-h8mv-ghfj) · [PyJWT](https://github.com/advisories/GHSA-42vr-xj54-vc7v) |
| Python data and runtime | Pillow `13.0.0`, PyMySQL `1.2.4`, cryptography `50.0.2`, AnyIO `4.16.0` and opentelemetry-api `1.45.2` meet the fixed floors for the relevant records reviewed. The dotenv, idna and pytest advisories reviewed are also outside the pinned ranges. [Pillow](https://github.com/advisories/GHSA-wqgw-9xfh-qf2g) · [PyMySQL](https://github.com/advisories/GHSA-v9hf-5j83-6xpp) · [cryptography](https://github.com/advisories/GHSA-g6cj-pr64-35w5) · [AnyIO](https://github.com/advisories/GHSA-82r6-8w77-94w6) · [OpenTelemetry](https://github.com/advisories/GHSA-mf5v-w3w3-f6cg) |
| Mobile build tooling | The historical minimatch findings are outside the current `11.0.13` ranges, but **GHSA-x3pc-7mcg-p4r2** affects both locked `11.0.13` copies under Fingerprint and TypeScript ESLint. The maintainer lists `11.0.14` as fixed. These copies are outside the Railway Python image. Move both overrides to the fixed release or a newer compatible fixed patch in an approved mobile dependency change, review the resolved versions, and rerun mobile and build checks before the APK build. The targeted Zod record is fixed by the locked `4.6.7`. [Earlier minimatch advisory](https://github.com/advisories/GHSA-c859-jr93-m5j4) · [New minimatch advisory](https://github.com/isaacs/minimatch/security/advisories/GHSA-x3pc-7mcg-p4r2) · [Zod](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) |

No reviewed record identified an affected Python runtime pin requiring a change for private D4 verification. The workspace could not resolve the advisory API endpoints, so this review does not establish a full automated Python inventory or Linux image scan. Before public HTTPS, audit the exact Python pins and Linux image, including OS packages and bundled native libraries, and resolve or explicitly disposition applicable findings. Re-run the npm audit when refreshing the mobile lockfile. The static packaging review found 76 files under the proposed Git upload paths, all matching expected source and config types. Checks for common private-key and token markers found no matches in the reviewed backend paths. Representative local environment, keystore and dump names are ignored, and the Docker build context explicitly excludes credentials and database artifacts. The Railway image build remains deferred.

## D4 acceptance on Railway Trial

**D4 closed on 2026-12-19 for the synthetic portfolio showcase on Railway Trial.** The owner accepted the D3 Windows baseline and approved D4 verification using Trial credits within recurring Free resource limits. The hosted walkthrough used Expo Go on the physical Android 13 phone. The [approved requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix) rows **2-4, 8, 10-11, 13-19, 26, 28, 32, 34-37** cover the hosted and standalone milestone. D5 covers the signed APK acceptance and delivery checks.

The source baseline is `dd15a57` on `develop`. The deployed API includes the approved Dockerfile and Python dependency refresh on top of that baseline. The post-sign-in and sign-out redirect correction was verified in the Expo Go client. Those changes and this evidence are present in the working tree. D4.1 used the verified Railway Trial account. D4.2 tuned the MySQL 8.4.13 service. D4.3 verified the database and grants. D4.4 applied and verified the isolated `foodbridge_showcase` schema at `0013`. The owner locked the migration account after use. D4.5 verified private API startup and readiness before enabling HTTPS.

| Check | Accepted evidence |
| --- | --- |
| Linux image build and dependency installation | The Railway-built API runs the reviewed Python and Debian base and updated dependencies. The final audit verified the targeted advisory fixes and returned 19 residual Debian package matches and zero PyPI matches. The review above records their disposition for synthetic showcase acceptance. |
| MySQL 8.4 LTS and fresh migration | MySQL 8.4.13, the isolated schema, guarded upgrade and clean schema comparison at `0013` were verified. The hosted workflow exercised this schema. |
| Hosted privilege verification | Owner-supplied grants, authenticated migration identity, migration account lock, and the private API runtime identity check passed. |
| Container startup and HTTPS | Railway deployment health checks, the private API readiness check and public `/api/v1/health` and `/api/v1/ready` checks passed. The public API deployment was Active after redeploy. |
| Hosted workflow and persistence | The owner verified live sign-in and sign-out, onboarding, approval, publication with and without a photo, filtering, approximate discovery, exclusive whole-donation reservation, location visibility, handover with one completion per account, donor lock, recipient release and rebooking by a second verified recipient. The active and completed records were visible after the API redeploy. Detailed local cases remain in the Checkpoint 5 acceptance record. |
| Resource consumption | The chart sample at 03:01 local time was 0.0576 vCPU and 353 MB for the API. At 03:51 MySQL showed 0.0145 vCPU, 249 MB of memory and 169 MB used on the attached volume. These readings fit the published recurring Free limits. The dashboard showed $4.97 and 29 days of Trial remaining. |

**Open hosting checks.** Verify serverless sleep, wake, auth recovery and sustained usage during the recurring Free transition. Follow the backup and isolated restore procedure below before cutover and verify data and volume persistence on Free. The signed Android walkthrough is recorded in the [D5 acceptance and local delivery](#d5-acceptance-and-local-delivery) section.

## Trial to Free handover

**Pre-cutover check (2026-12-20).** The owner's CLI showed the FoodBridge production API and MySQL online. MySQL used `mysql:8.4.13.1` and the attached `mysql-volume-zxJt` at `/var/lib/mysql` showed 170 MB used. The separate `mysql-volume` remained detached and showed 155 MB used. Keep both volumes while reviewing the eventual one-volume handover. The Plans screenshot showed **27 days remaining** and **$4.74 of Trial credit**. The visible upgrade option was Hobby. Free cutover remains pending.

The Windows restore method first passed on a synthetic SQL fixture in a new temporary MySQL 26.10 data directory. It used a unique shared-memory connection, verified that TCP was disabled, and returned revision `0013` and the expected two fixture rows after import. This work covers requirements matrix rows **34–35**. [Requirements matrix](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

**Hosted restore rehearsal passed (2026-12-20).** The owner exported `foodbridge_showcase` from MySQL `8.4.13`. The 390,315-byte file `foodbridge-showcase.RX15AwVc.sql` was downloaded under its original filename into the protected backup folder. Its local SHA-256 matched Railway's `bba3026abac3b690d8c1c3cde1eaf6feaa2cc58e4b1fc82ce877b2e67c880bf0`. Restoring the verified file through standard input into a disposable Windows MySQL `26.10.0` instance reproduced all 19 table definitions, revision `0013`, and the reported baseline counts of 4 users, 3 organisations, 3 donations, 3 reservations and 3 pickup snapshots. The instance used its own data directory and a unique shared-memory connection with TCP disabled. It shut down after verification and its temporary data directory was removed.

**Encrypted backup verified (2026-12-20).** The owner created `foodbridge-showcase.RX15AwVc.7z` in the protected backup folder and reported that 7-Zip's password-protected archive test passed. The output showed one 390,315-byte member and AES encryption. The 170,482-byte archive has SHA-256 `1b1c04fbb0c08206d43c719e836dc032eac66352990243c94e85a6a65efcf34c`. Keep the archive and its private passphrase available before cutover. Cleanup of the two temporary SQL copies remains to be confirmed. Take a fresh verified export before cutover if the showcase data changes.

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

## D3 Git review commands

Run on `develop` only once you approve the staging scope. Review the index first so an earlier staged change does not enter this commit. The explicit list excludes the separate Checkpoint 5 handoff, traceability and acceptance document edits and the Android version change in `mobile/app.json`. Use patch staging for shared documents and keep unrelated release-only hunks in your working tree. If Git combines two changes in one hunk, use `s` to split it or `e` to stage only the hosting portion.

~~~powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge'
if ((git branch --show-current).Trim() -ne 'develop') { throw 'Expected develop.' }
git status --short --branch
git diff --cached --name-status
# Stop and review if any files were already staged.
$fbD3Paths = @(
    '.env.example', '.gitignore',
    'backend/.dockerignore', 'backend/Dockerfile', 'backend/alembic/env.py',
    'backend/app/main.py', 'backend/app/core/config.py', 'backend/app/core/database.py',
    'backend/app/services/maintenance.py', 'backend/app/cli/create_admin.py',
    'backend/app/cli/migrate_showcase.py',
    'backend/app/api/v1/__init__.py', 'backend/app/api/v1/auth.py',
    'backend/app/api/v1/donations.py', 'backend/app/api/v1/geography.py',
    'backend/app/api/v1/home.py', 'backend/app/api/v1/organisations.py',
    'backend/app/api/v1/ready.py', 'backend/app/api/v1/reservations.py',
    'backend/tests/test_hosted_showcase.py',
    'mobile/app.config.js', 'mobile/tests/android-release-config.test.mjs',
    'docs/API.md', 'docs/ANDROID_APK_HOSTED_PLAN.md', 'docs/RAILWAY_DEPLOYMENT.md'
)
git add -- $fbD3Paths
git add -p -- AGENTS.md README.md ROADMAP.md docs/ARCHITECTURE.md docs/DATABASE.md docs/DECISIONS.md docs/PROJECT_SPEC.md
git diff --cached --check
if ($LASTEXITCODE -ne 0) { throw 'Resolve staged whitespace errors before committing.' }
git diff --cached --stat
git diff --cached
git status --short --branch
~~~

After confirming the staged diff and explicitly approving the commit and push:

~~~powershell
git commit -m "feat: prepare FoodBridge for Railway showcase hosting"
git log -1 --oneline
git status --short --branch
git push origin develop
~~~
