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
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```
