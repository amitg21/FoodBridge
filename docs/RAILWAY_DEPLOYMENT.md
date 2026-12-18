# FoodBridge Railway Free runbook

Gate D4 authorises provisioning and deployment. Gate D5 covers maps, signing and standalone Android acceptance. Use fictional accounts, pins, food and photos throughout the hosted showcase. [Approved requirements 2–4, 8, 10–11, 13–19, 26, 28, 32, 34–37](FOODBRIDGE_VISION_PROPOSAL.md#requirements-traceability-matrix)

**D3 local acceptance is recorded below.** The owner approved running Linux and hosted verification directly on Railway in D4. The Windows/Expo Go workflow requires no local Docker, WSL, Linux, hardware virtualization or Android emulator. No GitHub Actions workflow is needed for this check. Verify the image, credentials, fresh database and container readiness privately before creating the API's public domain. [D3 local acceptance](#d3-local-acceptance)

## 1. Verify the workspace plan

Sign in to Railway without a payment card. Confirm Free on the Plans page. A new account can start on a separate Trial grant. GitHub verification affects Trial networking, and Railway documents a switch to Free after Trial exhaustion. Confirm private DNS and outbound Photon access in D4. Free currently lists one project, three service slots, up to 0.5 GB RAM per service, one 0.5 GB volume, a generated HTTPS domain, and $5 monthly resource credit. The two services share the allowance and can sleep. Exhausting credit stops them until the next cycle. [Free plan and Trial](https://docs.railway.com/pricing/free-plan) · [Serverless](https://docs.railway.com/deployments/serverless)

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

Add a MySQL service named **MySQL** in the same environment. Inspect the image and version. Use a supported, pinned MySQL image. MySQL 8.4 LTS is the Linux candidate pending a clean migration and workflow rehearsal on that exact image. The accepted Windows baseline uses MySQL 26.10. Confirm the volume is mounted at the template's data directory (typically /var/lib/mysql). Keep MySQL private and remove a public TCP proxy if present. Check baseline memory and disk use including redo and binary logs against Free limits. Confirm the selected charset, collation, SQL mode, FK enforcement and default isolation during D4. [Railway MySQL](https://docs.railway.com/databases/mysql) · [Private networking](https://docs.railway.com/networking/private-networking)

From PowerShell run `railway ssh --service MySQL`. In the Linux container, use `mysql --user=root --password` and enter the service's root password privately. Run the following inside MySQL. Save the generated account passwords in your own password manager.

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

## 3. Set up API variables and run the migrations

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

Create a temporary private **Migration** service in the same environment. It briefly uses the third Free slot. Give it the same `FOODBRIDGE_HOSTED_MODE` and `FOODBRIDGE_PUBLIC_HOST` variables as the API plus `MIGRATION_DB_HOST` (same private reference), `MIGRATION_DB_PORT=3306`, `MIGRATION_DB_NAME=foodbridge_showcase`, `MIGRATION_DB_USER=foodbridge_migrate`, and its dedicated `MIGRATION_DB_PASSWORD`. Leave the service without a domain or healthcheck, set restart policy to Never and set Start Command to:

~~~sh
sh -c 'python -m app.cli.migrate_showcase upgrade && python -m app.cli.migrate_showcase current && python -m app.cli.migrate_showcase check'
~~~

Upload the same reviewed backend image source in the linked temporary PowerShell directory:

~~~powershell
railway up backend --path-as-root --service Migration
~~~

Confirm the build uses the reviewed Dockerfile and installs the pinned runtime dependencies. Record the selected MySQL version, the migration job's successful exit, revision 0013 at head, and the clean schema comparison. The showcase command offers upgrade to head, current-head verification and schema comparison. It checks hosted mode, the private hostname, schema, migration account and the server's authenticated identity. Inspect both accounts' grants against the two SQL statements above. Verify the runtime identity has DML on the showcase schema and lacks DDL, grant authority and access to other application schemas. Keep migration credentials out of API and pre-deploy variables. Once confirmed, delete the temporary Migration service and lock the migration account from private MySQL. Unlock it only for approved migrations. [Start command](https://docs.railway.com/deployments/start-command)

MySQL DDL can partially commit. If a migration fails, pause, capture the error, and inspect the revision and applied DDL. Get approval before rebuilding a confirmed empty target. For a populated deployment, rehearse recovery against a restored copy, then implement forward repair with a verified backup.

## 4. Verify the private API, then enable public HTTPS

In the linked temporary PowerShell directory, deploy the API with private networking only:

~~~powershell
railway up backend --path-as-root --service API
railway ssh --service API
~~~

If the CLI needs an explicit SSH target for the private service, use the service instance ID shown by Railway. Confirm successful Linux startup and the deployment readiness check. In the API container, repeat readiness over its loopback using the Railway probe hostname and provision the synthetic administrator at the interactive prompt:

~~~sh
python -c 'import os,urllib.request as u; r=u.Request("http://127.0.0.1:"+os.environ["PORT"]+"/api/v1/ready",headers={"Host":"healthcheck.railway.app"}); print(u.urlopen(r,timeout=10).read().decode())'
python -m app.cli.create_admin --hosted --email 'admin@foodbridge.invalid' --display-name 'Showcase administrator'
~~~

Complete the [pre-publication checklist](#d4-deferred-verification) while the API is private. Then generate the API's public Railway domain, replace the placeholder with that hostname and deploy the same reviewed source with the updated variable. From PowerShell verify the real HTTPS edge:

~~~powershell
$fbApi = 'https://REPLACE-WITH-GENERATED-DOMAIN.up.railway.app/api/v1'
Invoke-RestMethod "$fbApi/health"
Invoke-RestMethod "$fbApi/ready"
~~~

Both health routes should return `{"status":"ok"}`. Readiness requires the live database identity, current schema and distinct auth/OTP configuration. For a timeout or 503, check the effective source root, listening port, hostname, private DNS, DB grants and Alembic status. The Railway probe uses `healthcheck.railway.app`. The public HTTPS edge supplies the HTTPS indication for the configured hostname. Keep the API reachable only via Railway's HTTPS edge for public traffic. Uvicorn ignores forwarded client identities. Hosted registration, sign-in, refresh and logout have shared in-memory quotas and retain the existing account and OTP protections. Hosted ingress does not serve API documentation or local fixture endpoints. [Public networking](https://docs.railway.com/networking/public-networking/specs-and-limits) · [Railway SSH](https://docs.railway.com/cli/ssh)

## 5. Operate and accept the portfolio demo

Use one API replica and worker. Hosted connections close when returned. Authenticated activity triggers bounded post-response cleanup at most once per minute. Workflow checks enforce deadlines and expiry even after sleep. Expect cold-start delay or a transient 502. Retry a read or sign-in manually after a brief wait. For an interrupted mutation, check the app's existing recovery state before submitting again. Monitor memory, disk, signup, photos and credit. If credit is exhausted, wait for the next cycle and check service recovery. A client can consume the shared quota temporarily, and throttles reset on process restart. Email ownership, account recovery and stronger long-term abuse controls remain outside this portfolio milestone. Assess signup and storage abuse before wider distribution.

Verify which backup features the Free dashboard offers. Keep an encrypted off-platform logical backup and test restoration into an isolated target. From the private MySQL Linux shell, use `mysqldump --single-transaction --no-tablespaces --user=root --password foodbridge_showcase > /tmp/foodbridge-showcase.sql`. Retrieve it over authorised SFTP, verify checksum and a disposable restore, then remove the temporary dump. Keep the signing key separately. [Backups](https://docs.railway.com/volumes/backups) · [Railway SFTP](https://docs.railway.com/cli/ssh)

Record Pass/Fail, deployment commit, DB version and revision, device and Android version, and non-sensitive evidence. Hosted and physical checks remain pending.

- Verify health/readiness, donor and recipient registration and sign-in, organisation onboarding, pin and search, and recipient-only admin approval.
- Post several items with a fictional photo, then repeat without a photo. Check both discovery directions, filters and coarse public projections.
- Check whole-donation reservation, competing and duplicate reservations, donor cancellation constraints, recipient release and expiry.
- Issue OTP as donor, check privacy, retention, expiry and incorrect entry, then complete pickup exactly once. Check Home counts and History for both parties.
- Edit profile contacts. Check authorised phone consent and directions, and denial of exact pickup details to unrelated organisations.
- Let services sleep, then verify cold-start and auth recovery. Redeploy and verify hosted records persist.
- During D5, install the signed APK and repeat the workflow on physical Android using mobile data with Expo Go and Metro closed and USB disconnected.

## 6. Card-free maps and Android build

Google Maps SDK for Android requires enabled billing and a restricted key, even for zero-cost usage. The Expo Go key does not ship in a standalone APK. MapLibre React Native with OpenFreeMap is the leading card-free candidate. OpenFreeMap publishes a keyless tile endpoint with OpenFreeMap, OpenMapTiles and OpenStreetMap attribution. MapLibre requires a native build and its Expo plugin. Confirm SDK 58 compatibility, attribution, markers, camera, tap-to-pin, permissions and rendering against Stitch in a physical Android spike before choosing it. External Google Maps directions links are separate. Photon remains the backend's independent geocoder. Its public endpoint is best-effort and can throttle, so retain pin selection during an outage. [Google billing](https://developers.google.com/maps/documentation/android-sdk/usage-and-billing) · [MapLibre Expo setup](https://maplibre.org/maplibre-react-native/docs/setup/expo/) · [OpenFreeMap](https://openfreemap.org/) · [Photon](https://github.com/komoot/photon)

After map approval, check current EAS Free availability. For EAS, configure an internal preview profile with Android build type apk. Set `EXPO_PUBLIC_API_BASE_URL=https://<generated-host>/api/v1`, `FOODBRIDGE_ANDROID_RELEASE=1`, and the restricted Maps key when retaining the current renderer. Preserve package com.amitg21.foodbridge and use the owner's signing key. Check the APK via `apksigner verify --print-certs <apk>` and PowerShell `Get-FileHash -Algorithm SHA256 <apk>`. A Windows-native build remains an option for D5. [Expo APK builds](https://docs.expo.dev/build-reference/apk/)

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

## D4 deferred verification

The owner accepted the D3 Windows baseline and approved D4 on Railway Free, beginning with private verification. Keep the verified Expo pins and handle minimatch remediation in a separate maintenance task before D5. Use a fresh private `foodbridge_showcase` database with separate runtime and migration accounts. Public HTTPS follows successful private checks. Map replacement, EAS Build and APK publication remain outside D4.

Every item below is pending. Perform the pre-publication checks directly on Railway in the approved isolated environment. Capture the reviewed Git SHA, image build evidence, installed versions, sanitized grants and readiness result.

| Deferred check | Required evidence |
| --- | --- |
| Linux image build and dependency installation | Successful Railway build and image startup on the reviewed Dockerfile, pinned runtime packages and successful image `pip check`. Review the dependency and base-image scan. |
| MySQL 8.4 LTS and fresh migration | Selected MySQL image/version, fresh isolated schema, guarded upgrade and clean schema check at `0013`. Verify initial settings and keep all local database records separate. |
| Hosted privilege verification | Inspect and record the migration and API accounts' effective grants and identities. Keep MySQL private and migration secrets out of the API. |
| Container startup | API starts privately and the deployment probe and private readiness both pass. Enable a public HTTPS domain only after the preceding checks pass. |
| Hosted workflow | Run the fictional donor, recipient and admin acceptance in section 5 and record the results. |
| Resource consumption | Measure actual memory, volume use, credit, and sleep/wake behavior before distribution. |

D5 separately covers maps, signing and physical Android acceptance.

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
