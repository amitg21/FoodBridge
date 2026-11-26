# foodbridge
An intelligent food surplus redistribution platform.

## Run the mobile app on Windows

The welcome screen uses Expo SDK 58, React Native, TypeScript and Expo Router. The initial device test uses the SDK 58 version of [Expo Go for Android](https://expo.dev/go?device=true&platform=android&sdkVersion=58) on a physical Android 13 phone.

1. Connect the Windows PC and phone to the same trusted Wi-Fi network. Install or update Expo Go on the phone using the link above.
2. From the repository root in PowerShell, install the locked dependencies and start Metro.

   ```powershell
   cd mobile
   npm ci
   npm start
   ```

3. In Expo Go, tap **Scan QR code** and scan the QR code shown in PowerShell. Confirm the screen shows **FoodBridge** and **Bridging surplus and need.**

If Expo Go prompts for sign-in, run `npx expo login` from `mobile/` and sign in to the same Expo account on the phone. If the phone cannot reach Metro, confirm both devices are on the same local network. If Windows prompts for firewall access for Node.js, allow it on the trusted private network only.

Run the initial checks from `mobile/`.

```powershell
npm run typecheck
npm run lint
```

Future integrations that need native code outside Expo Go will use a custom Android development build on the physical phone. The initial Expo Go launch only needs Node.js, npm and the phone. See the [technical architecture](docs/ARCHITECTURE.md) for the planned backend and native workflows.

## Run the backend on Windows

From the repository root in PowerShell, verify the Python version, create an isolated environment, and start FastAPI. This setup was tested on CPython 3.14.6. The venv executable can be used directly from PowerShell.

```powershell
cd backend
py -3.14 --version
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second PowerShell window, run the liveness check. Expect HTTP 200 and `{"status":"ok"}`. The health endpoint works without MySQL connectivity, a `.env` file, DB credentials, or JWT and OTP secrets.

```powershell
curl.exe -i http://127.0.0.1:8000/api/v1/health
```

Run the backend checks from `backend/`.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -m "not mysql"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

### Configure local MySQL for P0.7

Use the existing `MySQL2610` service on `127.0.0.1:3306`. Open its MySQL client from PowerShell and enter your admin password at its local prompt.

```powershell
& 'C:\Program Files\MySQL\MySQL Server 26.10\bin\mysql.exe' --protocol=TCP --host=127.0.0.1 --port=3306 --user=root --password
```

In MySQL, check whether the proposed names are available. If any proposed schema or account already exists, stop and verify that it belongs to FoodBridge before changing it.

```sql
SELECT VERSION(), @@GLOBAL.partial_revokes, @@default_storage_engine;
SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA
WHERE SCHEMA_NAME IN ('foodbridge_dev', 'foodbridge_test');
SELECT User, Host FROM mysql.user
WHERE User IN ('foodbridge_app', 'foodbridge_migrate', 'foodbridge_test');
```

Create the two dedicated schemas and the three loopback-only accounts. MySQL returns the generated passwords on screen. Save them privately for the next steps.

```sql
CREATE DATABASE foodbridge_dev CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE foodbridge_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'foodbridge_app'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY RANDOM PASSWORD;
CREATE USER 'foodbridge_migrate'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY RANDOM PASSWORD;
CREATE USER 'foodbridge_test'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY RANDOM PASSWORD;
```

With `partial_revokes` off (`0`), use the grants below. With it on (`1`), omit the backslash before each underscore in the three `ON` clauses. The runtime account gets data privileges only. The other accounts can also create Alembic's version table within their own schema.

```sql
GRANT SELECT, INSERT, UPDATE, DELETE ON `foodbridge\_dev`.* TO 'foodbridge_app'@'127.0.0.1';
GRANT CREATE, SELECT, INSERT, UPDATE, DELETE ON `foodbridge\_dev`.* TO 'foodbridge_migrate'@'127.0.0.1';
GRANT CREATE, SELECT, INSERT, UPDATE, DELETE ON `foodbridge\_test`.* TO 'foodbridge_test'@'127.0.0.1';
EXIT;
```

From the repository root, create `.env` if you do not already have one and open it locally.

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
notepad.exe .env
```

Keep the `DB_NAME=foodbridge_dev`, `DB_USER=foodbridge_app`, `TEST_DB_NAME=foodbridge_test`, and `TEST_DB_USER=foodbridge_test` values from the template. Fill `DB_PASSWORD` and `TEST_DB_PASSWORD` with the corresponding generated passwords. Keep `.env` private. To preserve punctuation, enclose values in single quotes and escape any literal single quote or backslash with a backslash. If a password contains `${...}`, set that password through its process environment variable to preserve it literally. Leave JWT and OTP secrets blank for P0.7.

From `backend/`, run the MySQL checks. They query development with read-only SQL and run Alembic only in `foodbridge_test`. Run them first with the newly created empty test schema.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -m mysql
.\.venv\Scripts\python.exe -m alembic -x target=test current
```

To apply the baseline to the dedicated **development** schema, temporarily provide the migration account in a PowerShell 7 session. Start the API separately with the runtime credentials in `.env`.

```powershell
$previousDbUser = $env:DB_USER
$previousDbPassword = $env:DB_PASSWORD
try {
    $env:DB_USER = 'foodbridge_migrate'
    $env:DB_PASSWORD = Read-Host 'FoodBridge migration account password' -MaskInput
    .\.venv\Scripts\python.exe -m alembic upgrade head
} finally {
    $env:DB_USER = $previousDbUser
    $env:DB_PASSWORD = $previousDbPassword
}
```

Restart Uvicorn after editing `.env`. With valid credentials and MySQL reachable, both commands return HTTP 200 and `{"status":"ok"}`. When MySQL is unavailable or configuration is missing, `/ready` returns a generic 503 and `/health` still returns 200.

```powershell
curl.exe -i http://127.0.0.1:8000/api/v1/health
curl.exe -i http://127.0.0.1:8000/api/v1/ready
```
