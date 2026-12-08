# Gate 1 acceptance runbook

Run this on the local Windows development checkout in **Windows PowerShell 5.1** with a physical Android 13 phone, USB debugging and SDK 58 Expo Go. Use only disposable demo accounts under `example.invalid`, fictional organisation names and the synthetic location below. Enter passwords only in the phone's password fields, PowerShell's secure prompts or the administrator CLI's private prompt. Stop any terminal transcript before starting. The API checks report outcomes without printing credentials or response bodies.

## 1. Start the backend and connect Android

In PowerShell window A, start the API with the configured development runtime account. Both schemas should already report Alembic `0004 (head)`.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

In PowerShell window B, connect and authorize one USB device. `adb devices` should show its state as `device`. The two reverse entries should list ports 8000 and 8081.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\mobile'
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
& $adb devices
& $adb -d reverse tcp:8000 tcp:8000
if ($LASTEXITCODE -ne 0) { throw 'API USB forwarding failed.' }
& $adb -d reverse tcp:8081 tcp:8081
if ($LASTEXITCODE -ne 0) { throw 'Metro USB forwarding failed.' }
& $adb -d reverse --list
$env:EXPO_PUBLIC_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm exec -- expo start --go --localhost --port 8081 --clear
```

Open `exp://127.0.0.1:8081` in Expo Go. Keep the USB cable attached and leave Metro running.

In Windows PowerShell window C, check both API endpoints, generate fresh demo emails, and provision the administrator using the existing CLI. The CLI prompts privately for a new password and confirmation. Use different demo passwords with at least 15 characters for all three accounts. Keep window C open for step 3.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$PSVersionTable.PSVersion
$api = 'http://127.0.0.1:8000/api/v1'
foreach ($endpoint in 'health', 'ready') {
    try {
        $check = Invoke-WebRequest -UseBasicParsing -Uri "$api/$endpoint" -TimeoutSec 5 -MaximumRedirection 0 -ErrorAction Stop
    } catch {
        $failedResponse = $_.Exception.Response
        if ($null -ne $failedResponse) {
            throw "$endpoint returned HTTP $([int]$failedResponse.StatusCode), expected 200."
        }
        throw "$endpoint check failed. Confirm Uvicorn and MySQL are running."
    }
    try { $payload = ConvertFrom-Json -InputObject $check.Content -ErrorAction Stop }
    catch { throw "$endpoint returned invalid JSON." }
    if ([int]$check.StatusCode -ne 200 -or $payload.status -cne 'ok') {
        throw "$endpoint did not return HTTP 200 and status ok."
    }
    "$endpoint HTTP 200 (status ok)"
}
$run = [guid]::NewGuid().ToString('N').Substring(0, 10)
$donorEmail = "gate1-donor-$run@example.invalid"
$recipientEmail = "gate1-recipient-$run@example.invalid"
$adminEmail = "gate1-admin-$run@example.invalid"
"Donor $donorEmail"
"Recipient $recipientEmail"
.\.venv\Scripts\python.exe -m app.cli.create_admin --email $adminEmail --display-name 'Gate 1 Synthetic Admin'
if ($LASTEXITCODE -ne 0) { throw 'Synthetic admin provisioning failed.' }
```

Expect PowerShell version `5.1`, `health HTTP 200 (status ok)`, `ready HTTP 200 (status ok)`, two synthetic emails and a confirmation that the synthetic administrator was created.

## 2. Register, sign in and onboard on Android

1. Register the generated donor email with display name **Gate 1 Synthetic Donor** and role **Donor**. Sign in and create **Gate 1 Demo Pantry**. Confirm **Pending verification** and use **View profile** to check the donor identity. Sign out.
2. Register the generated recipient email with display name **Gate 1 Synthetic Recipient** and role **Recipient**. Sign in and create **Gate 1 Demo Kitchen**. Check **Pending verification** and the recipient profile. Leave the recipient signed in.
3. If either account already has an organisation or starts in a different verification state, start a new run with fresh synthetic emails.

## 3. Verify authorization, decisions and replay

In the same Windows PowerShell window C, paste the whole block. Enter the three demo passwords when `Read-Host -AsSecureString` prompts. The script uses the .NET HTTP client included with Windows PowerShell 5.1 to check both success and error responses. It reads the mobile-created organisations, tests blocked access, approves both using the current status and version, and checks duplicate replay and stale decisions. It briefly suspends the synthetic donor to check that a suspended organisation cannot edit a location. The donor finishes **Verified** at version 3 and the recipient finishes **Verified** at version 1.

```powershell
Add-Type -AssemblyName System.Net.Http -ErrorAction Stop
$gateHandler = [System.Net.Http.HttpClientHandler]::new()
$gateHandler.UseProxy = $false
$gateHandler.AllowAutoRedirect = $false
$gateClient = [System.Net.Http.HttpClient]::new($gateHandler)
$gateClient.Timeout = [TimeSpan]::FromSeconds(10)

function Invoke-GateApi {
    param(
        [string]$Method, [string]$Path, [int]$Status,
        [hashtable]$Headers = @{}, [hashtable]$Body,
        [string]$ErrorCode
    )
    $request = [System.Net.Http.HttpRequestMessage]::new(
        [System.Net.Http.HttpMethod]::new($Method.ToUpperInvariant()), [uri]"$api$Path"
    )
    $response = $null
    try {
        foreach ($header in $Headers.GetEnumerator()) {
            $request.Headers.Add([string]$header.Key, [string]$header.Value)
        }
        if ($null -ne $Body) {
            $json = ConvertTo-Json -InputObject $Body -Compress -ErrorAction Stop
            $request.Content = [System.Net.Http.StringContent]::new(
                $json, [System.Text.Encoding]::UTF8, 'application/json'
            )
        }
        $response = $gateClient.SendAsync($request).GetAwaiter().GetResult()
        $actualStatus = [int]$response.StatusCode
        $content = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
    } catch {
        throw "$Method $Path failed to send or read the local API response."
    } finally {
        if ($null -ne $response) { $response.Dispose() }
        $request.Dispose()
    }
    if ($actualStatus -ne $Status) {
        throw "$Method $Path returned HTTP $actualStatus, expected $Status."
    }
    if ($Status -eq 204) {
        if ($content) { throw "$Method $Path returned a body with HTTP 204." }
        return
    }
    try { $result = ConvertFrom-Json -InputObject $content -ErrorAction Stop }
    catch { throw "$Method $Path returned invalid JSON." }
    if ($ErrorCode -and $result.error.code -cne $ErrorCode) {
        throw "$Method $Path did not return $ErrorCode."
    }
    return $result
}

function Get-GateSession([string]$Email) {
    $password = Read-Host "Demo password for $Email" -AsSecureString
    try {
        $session = Invoke-GateApi -Method Post -Path '/auth/login' -Status 200 -Body @{
            email = $Email
            password = [System.Net.NetworkCredential]::new('', $password).Password
        }
        if (-not $session.access_token -or -not $session.refresh_token -or $session.token_type -cne 'bearer') {
            throw 'Login did not return the expected session fields.'
        }
        return $session
    } finally { $password.Dispose() }
}

function New-GateDecision($Snapshot, [string]$Action, [string]$Reason) {
    return @{
        action = $Action
        expected_status = $Snapshot.verification_status
        expected_version = $Snapshot.verification_version
        reason = $Reason
    }
}

function Assert-GateVersion($Profile, [string]$State, [int]$Version) {
    if ($null -eq $Profile.verification_version -or $Profile.verification_status -cne $State -or $Profile.verification_version -ne $Version) {
        throw "Expected verification state $State and version $Version."
    }
}

try {
    $donorSession = Get-GateSession $donorEmail
    $recipientSession = Get-GateSession $recipientEmail
    $adminSession = Get-GateSession $adminEmail
    $donorAuth = @{ Authorization = "Bearer $($donorSession.access_token)" }
    $recipientAuth = @{ Authorization = "Bearer $($recipientSession.access_token)" }
    $adminAuth = @{ Authorization = "Bearer $($adminSession.access_token)" }

    $null = Invoke-GateApi -Method Get -Path '/users/me/organisation' -Status 401 -ErrorCode 'INVALID_CREDENTIALS'
    $donor = (Invoke-GateApi -Method Get -Path '/users/me/organisation' -Headers $donorAuth -Status 200).organisation
    $recipient = (Invoke-GateApi -Method Get -Path '/users/me/organisation' -Headers $recipientAuth -Status 200).organisation
    Assert-GateVersion $donor 'PENDING' 0
    Assert-GateVersion $recipient 'PENDING' 0
    if ($donor.type -ne 'DONOR' -or $recipient.type -ne 'RECIPIENT' -or $donor.id -eq $recipient.id) {
        throw 'The demo organisation memberships do not match the two roles.'
    }
    $donorPath = "/organisations/$($donor.id)"
    $recipientPath = "/organisations/$($recipient.id)"
    $null = Invoke-GateApi -Method Get -Path $recipientPath -Headers $donorAuth -Status 404 -ErrorCode 'NOT_FOUND'
    $null = Invoke-GateApi -Method Patch -Path $donorPath -Headers $recipientAuth -Status 404 -ErrorCode 'NOT_FOUND' -Body @{
        name = 'Gate 1 Cross-Organisation Check'
    }
    $donorSnapshot = Invoke-GateApi -Method Get -Path $donorPath -Headers $adminAuth -Status 200
    $recipientSnapshot = Invoke-GateApi -Method Get -Path $recipientPath -Headers $adminAuth -Status 200
    $approveDonor = New-GateDecision $donorSnapshot 'APPROVE' 'REVIEW_COMPLETED'
    $approveRecipient = New-GateDecision $recipientSnapshot 'APPROVE' 'REVIEW_COMPLETED'

    $null = Invoke-GateApi -Method Post -Path "$donorPath/verify" -Status 403 -ErrorCode 'FORBIDDEN' -Body $approveDonor -Headers (
        $donorAuth + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    )
    'Passed: HTTP 401 without sign-in, HTTP 403 for self-approval, and HTTP 404 for cross-organisation read and write.'

    $donorDecision = $adminAuth + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    $donorApproved = Invoke-GateApi -Method Post -Path "$donorPath/verify" -Headers $donorDecision -Body $approveDonor -Status 200
    Assert-GateVersion $donorApproved 'VERIFIED' 1
    $recipientApproved = Invoke-GateApi -Method Post -Path "$recipientPath/verify" -Status 200 -Body $approveRecipient -Headers (
        $adminAuth + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    )
    Assert-GateVersion $recipientApproved 'VERIFIED' 1
    $null = Invoke-GateApi -Method Post -Path "$donorPath/verify" -Status 409 -ErrorCode 'VERIFICATION_STATE_CONFLICT' -Body $approveDonor -Headers (
        $adminAuth + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    )
    'Passed: both approvals returned HTTP 200; the stale snapshot returned HTTP 409.'

    $location = Invoke-GateApi -Method Post -Path '/locations' -Headers $donorAuth -Status 201 -Body @{
        organisation_id = $donor.id
        label = 'Gate 1 Synthetic Pickup'
        address_private = 'Synthetic pickup point, no real address'
        latitude = 0
        longitude = 0
    }
    $locationPath = "/locations/$($location.id)"
    $null = Invoke-GateApi -Method Get -Path $locationPath -Headers $recipientAuth -Status 404 -ErrorCode 'NOT_FOUND'
    $suspended = Invoke-GateApi -Method Post -Path "$donorPath/verify" -Status 200 -Body (
        New-GateDecision $donorApproved 'SUSPEND' 'POLICY_CONCERN'
    ) -Headers ($adminAuth + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() })
    Assert-GateVersion $suspended 'SUSPENDED' 2
    $null = Invoke-GateApi -Method Patch -Path $locationPath -Headers $donorAuth -Status 409 -ErrorCode 'ORGANISATION_STATE_CONFLICT' -Body @{
        label = 'Gate 1 Suspended Write Check'
    }
    $replayed = Invoke-GateApi -Method Post -Path "$donorPath/verify" -Headers $donorDecision -Body $approveDonor -Status 200
    Assert-GateVersion $replayed 'VERIFIED' 1
    $current = Invoke-GateApi -Method Get -Path $donorPath -Headers $adminAuth -Status 200
    Assert-GateVersion $current 'SUSPENDED' 2
    $restored = Invoke-GateApi -Method Post -Path "$donorPath/verify" -Status 200 -Body (
        New-GateDecision $current 'APPROVE' 'REVIEW_COMPLETED'
    ) -Headers ($adminAuth + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() })
    Assert-GateVersion $restored 'VERIFIED' 3
    $null = Invoke-GateApi -Method Post -Path "$donorPath/verify" -Status 409 -ErrorCode 'VERIFICATION_STATE_CONFLICT' -Body (
        New-GateDecision $donorApproved 'SUSPEND' 'POLICY_CONCERN'
    ) -Headers ($adminAuth + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() })
    $current = Invoke-GateApi -Method Get -Path $donorPath -Headers $adminAuth -Status 200
    Assert-GateVersion $current 'VERIFIED' 3
    'Passed: private location read returned HTTP 404; suspended write returned HTTP 409; replay preserved version; both organisations are verified.'
    'Passed: the stale version returned HTTP 409 even though the current status matched.'
} finally {
    foreach ($session in @($donorSession, $recipientSession, $adminSession)) {
        if ($session) {
            try {
                $null = Invoke-GateApi -Method Post -Path '/auth/logout' -Status 204 -Headers @{
                    Authorization = "Bearer $($session.access_token)"
                } -Body @{ refresh_token = $session.refresh_token }
            } catch {
                Write-Warning 'Could not revoke a temporary PowerShell demo session. Close this window after the run.'
            }
        }
    }
    $gateClient.Dispose()
    Remove-Variable -Name donorSession,recipientSession,adminSession,session,donorAuth,recipientAuth,adminAuth,donorDecision -ErrorAction SilentlyContinue
}
```

Expected output:

```text
Passed: HTTP 401 without sign-in, HTTP 403 for self-approval, and HTTP 404 for cross-organisation read and write.
Passed: both approvals returned HTTP 200; the stale snapshot returned HTTP 409.
Passed: private location read returned HTTP 404; suspended write returned HTTP 409; replay preserved version; both organisations are verified.
Passed: the stale version returned HTTP 409 even though the current status matched.
```

## 4. Verify physical Android session and recovery

1. On the recipient home screen, tap **Refresh verification status** and check **Verified**. Sign out and sign back in as the donor. Refresh and check **Verified** for the donor too.
2. While signed in as the donor, force-stop Expo Go from **Settings → Apps → Expo Go → Force stop** with the API still running. Reopen the same project. Confirm the signed-in home, current organisation and correct profile return without entering credentials. Repeat once to check that the rotated refresh token was stored.
3. With the donor still signed in and Metro running, stop only Uvicorn in window A with `Ctrl+C`. Tap **Refresh verification status** and check the connection error. Restart Uvicorn with the exact command in step 1. Tap **Retry organisation lookup** and check that **Verified** returns.
4. Repeat the outage with Expo Go force-stopped. Open the project while Uvicorn is down. If restoration cannot confirm renewal, expect the sign-in screen. Restart Uvicorn and sign in again with the demo donor account. Confirm the organisation loads.
5. From the donor profile, tap **Sign out**. Press Android Back. The protected home and profile must stay inaccessible. Force-stop and reopen Expo Go. It must stay signed out. From window C, also open the profile deep link and confirm the phone stays in the signed-out flow.

```powershell
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
& $adb -d shell am start -W -a android.intent.action.VIEW -d 'exp://127.0.0.1:8081/--/profile' host.exp.exponent
```

## 5. Record the result

Record the date, Android version, Expo Go version if known, health and readiness status, the four API **Passed** messages, both mobile verification labels, and the restoration, outage and logout outcomes. Share only those results. Stop the API and Metro with `Ctrl+C` when finished. Remove the two temporary forwards from window C if they are no longer in use.

```powershell
& $adb -d reverse --remove tcp:8000
& $adb -d reverse --remove tcp:8081
```

A failed check should include the step and the safe status or error code.

## Accepted result (2026-12-03)

Amit personally ran the complete runbook and approved Gate 1 for Phase 1. The run used Windows PowerShell `5.1.26100.9818` and a physical Android 13 phone with Expo Go. The Expo Go application version was not recorded.

| Windows and API checks | Confirmed result |
|---|---|
| Health and readiness | Both returned HTTP 200 with `status: ok`. |
| Synthetic onboarding | Fresh donor and recipient accounts registered, signed in and created their organisations. The existing CLI provisioned the synthetic administrator. |
| Authentication and organisation isolation | HTTP 401 without sign-in, HTTP 403 for self-approval and HTTP 404 for cross-organisation reads and writes. |
| Admin decisions | Both approvals returned HTTP 200. The stale snapshot returned HTTP 409. |
| Location privacy and replay | Private location read returned HTTP 404 and a suspended location edit returned HTTP 409. Idempotent replay returned the recorded result without advancing the version. |
| Matching status with a stale version | The stale version returned HTTP 409 even though the current status matched. The donor finished `VERIFIED` at version 3 and the recipient `VERIFIED` at version 1. |

| Physical Android 13 checks | Confirmed result |
|---|---|
| Verification refresh | Both organisations displayed **Verified** after refreshing. |
| Secure session restoration | SecureStore restored the session twice with the correct account and organisation details. |
| Backend outage and recovery | The outage showed the expected connection error. Restarting the backend restored organisation lookup. When renewal could not be confirmed during an outage, restoration required fresh sign-in. The fresh login after recovery succeeded. |
| Logout and navigation | Logout succeeded. Android Back left protected screens inaccessible, and force-stopping and reopening the app preserved the signed-out state. ADB returned `Status: ok` and `LaunchState: WARM` for the profile deep link. Amit confirmed the app stayed in the signed-out flow. |

See the [Phase 1 regression baseline](../README.md#phase-1-verified-baseline) for automated checks and public deployment requirements.
