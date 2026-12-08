# P2.4b mobile foundations

The mobile session exposes typed donation and recipient request list, detail, create, edit and cancel clients, plus owned location list and synthetic creation. P2.4b was accepted on 2026-12-07. Forms, navigation and the location picker belong to later checkpoints.

## Integration and recovery

- Refresh matching membership on entry, foregrounding and after verification failures. After an outage, refresh membership and the resource before enabling writes. Re-evaluate edit and cancel permission as the deadline passes. A stale resource remains read-only.
- Reads and pending operations are scoped to the current session, account, API URL and organisation. The provider invalidates these scopes on logout or identity changes. A membership role change within the same organisation preserves pending recovery and applies the current role to each dispatch. The query controllers discard obsolete reads and pagination callbacks. Offset pages can shift while other actors write, so use refresh to re-establish ordering. Server totals and offsets remain authoritative, and duplicate UUIDs are shown once.
- Forms preserve unchanged server timestamp strings and compare to microsecond precision. If reliable device-local ambiguity checking is unavailable, use explicit offset fields. Repeated times require an offset choice. Distance is validated in integer thousandths before serialization as a JSON number. Its upper bound is a storage limit.
- The mutation controller keeps at most one unresolved operation per workflow (donations, requests, or locations) in memory. The operation survives navigation and same-account refresh. Explicit retries of ambiguous keyed operations reuse the original serialized body and key. The local replay budget is 23 hours from first attempt. Backward jumps, unavailable clocks, or wall and monotonic elapsed times differing by more than one minute require reconciliation.
- With a validated receipt, fetch current detail by UUID using the known resource route. Retry failed detail reads alone. The controller requires a successful current detail read before retiring a keyed operation. A creation replay can still say OPEN when the current detail is cancelled.
- After an ambiguous PATCH or location POST, read the current detail or scoped list and explicitly review before starting another attempt. A matching field or location label cannot identify the earlier writer. Labels may repeat. Pending operations and drafts are lost on logout, scope change or process death. Reconcile the current records if a previous outcome is uncertain. SecureStore still holds only the accepted refresh credential and API scope.

## Verify randomness on Android 13 with Expo Go

The installed `expo@58.0.26` exports `requireOptionalNativeModule` and its bundle map lists `expo-crypto` in the `~58.0.8` range. SDK 58 Expo Go includes the native `ExpoCrypto` module. Its Android `randomUUID()` delegates to `java.util.UUID.randomUUID()`, which Android documents as cryptographically strong. The provider passes `generateOperationKey` to the mutation controller. It uses this Android module and accepts only a version 4 UUID with the standard variant. An unavailable or invalid source blocks keyed operations before dispatch. Existing npm dependencies and the lockfile are unchanged. [Expo SDK 58 Crypto reference](https://docs.expo.dev/versions/v58.0.0/sdk/crypto/) · [Android native implementation](https://github.com/expo/expo/blob/sdk-58/packages/expo-crypto/android/src/main/java/expo/modules/crypto/CryptoModule.kt) · [Android UUID reference](https://developer.android.com/reference/java/util/UUID#randomUUID())

Run in Windows PowerShell 5.1 with the SDK 58 Expo Go build and the physical Android 13 phone connected by USB. Close any existing Metro instance on port 8081 and keep the JavaScript debugger disconnected. This temporary route calls the production function twice and reports only whether it returned two distinct, validated keys. No API server or sign-in is required.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\mobile'
$adb = 'C:\Users\amitg\AppData\Local\Android\Sdk\platform-tools\adb.exe'
$androidVersion = & $adb -d shell getprop ro.build.version.release
if ($LASTEXITCODE -ne 0 -or "$androidVersion".Trim() -ne '13') { throw 'An Android 13 device is required for this check.' }
Write-Output "Android $androidVersion"
$goInfo = & $adb -d shell dumpsys package host.exp.exponent
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect Expo Go.' }
$goVersion = @($goInfo | Select-String -Pattern '^\s*version(Name|Code)=' | Select-Object -First 2)
if ($goVersion.Count -eq 0) { throw 'Expo Go version unavailable.' }
$goVersion
& $adb -d reverse tcp:8081 tcp:8081
if ($LASTEXITCODE -ne 0) { throw 'Could not forward Metro over USB.' }

$route = Join-Path (Get-Location) 'app\p24b-random-check.tsx'
if (Test-Path -LiteralPath $route) { throw 'Inspect the existing diagnostic path first.' }
$source = @'
import { Text, View } from 'react-native';
import { generateOperationKey } from '../services/secure-operation-key';

function verifyProductionKeys() {
  try {
    return generateOperationKey() !== generateOperationKey() ? 'PASS' : 'FAIL';
  } catch {
    return 'FAIL';
  }
}

export default function RandomCheck() {
  if (!__DEV__) return null;
  return <View style={{ flex: 1, justifyContent: 'center', padding: 24 }}>
    <Text>FoodBridge native operation keys</Text>
    <Text>{verifyProductionKeys()}</Text>
  </View>;
}
'@
New-Item -ItemType File -Path $route -Value $source -ErrorAction Stop | Out-Null
try {
    npm exec -- expo start --go --localhost --port 8081 --clear
} finally {
    if (Test-Path -LiteralPath $route) { Remove-Item -LiteralPath $route }
}
```

With Metro running, open the route from a second PowerShell window.

```powershell
$adb = 'C:\Users\amitg\AppData\Local\Android\Sdk\platform-tools\adb.exe'
& $adb -d shell am start -W -a android.intent.action.VIEW -d 'exp://127.0.0.1:8081/--/p24b-random-check' -p host.exp.exponent
```

Share the Android version, Expo Go version, and `PASS` or `FAIL`. Stop Metro to remove the route and confirm `app/p24b-random-check.tsx` is absent. If interrupted before cleanup, remove that single temporary file.

## Accepted result 2026-12-07

The user ran the production native operation-key diagnostic on a physical Android 13 phone in Expo Go. The screenshot showed `PASS`, and PowerShell `Test-Path` returned `False` for the temporary route after cleanup. The exact installed Expo Go version was unavailable because the ADB daemon could not start in the review session.

All 75 mobile tests, TypeScript, ESLint with zero allowed warnings, the offline Expo dependency compatibility check, and the Android bundle export passed. Node's existing `MODULE_TYPELESS_PACKAGE_JSON` warnings were non-fatal. The Expo compatibility check used the installed SDK dependency map. The accepted backend baseline is 644 tests and Alembic `0005`. Dependency pins and the lockfile are unchanged. Gate 2 remains open.

## Automated rerun commands

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\mobile'
npm test
if ($LASTEXITCODE -ne 0) { throw 'Mobile tests failed.' }
npm run typecheck
if ($LASTEXITCODE -ne 0) { throw 'TypeScript failed.' }
npm run lint
if ($LASTEXITCODE -ne 0) { throw 'ESLint failed.' }
$env:EXPO_OFFLINE = '1'
npx expo install --check
if ($LASTEXITCODE -ne 0) { throw 'Expo compatibility check failed.' }
npm exec -- expo export --platform android --max-workers 1 --output-dir (Join-Path $env:TEMP 'foodbridge-p24b-export')
if ($LASTEXITCODE -ne 0) { throw 'Android bundle export failed.' }
```
