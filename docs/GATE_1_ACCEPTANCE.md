# Gate 1 acceptance runbook

Run this on the local Windows development checkout with a physical Android 13 phone, USB debugging and SDK 58 Expo Go. Use only disposable demo accounts under `example.invalid`, fictional organisation names and the synthetic location below. Keep passwords in the phone's password fields or PowerShell's masked prompts. Close any terminal transcript before starting. The API checks below print status codes and verification states only.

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
npm exec -- expo start --go --localhost --port 8081
```

Open `exp://127.0.0.1:8081` in Expo Go. Keep the USB cable attached and leave Metro running.

In a third window, use PowerShell 7 (`pwsh`). Check both API endpoints, generate fresh demo emails, and provision the administrator using the existing CLI. The CLI prompts privately for a new password and confirmation. Use different demo passwords with at least 15 characters for all three accounts.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$api = 'http://127.0.0.1:8000/api/v1'
foreach ($endpoint in 'health', 'ready') {
    $check = Invoke-WebRequest -Uri "$api/$endpoint" -TimeoutSec 5
    if ([int]$check.StatusCode -ne 200) { throw "$endpoint failed." }
    "$endpoint HTTP 200"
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

## 2. Register, sign in and onboard on Android

1. Register the generated donor email with display name **Gate 1 Synthetic Donor** and role **Donor**. Sign in and create **Gate 1 Demo Pantry**. Confirm **Pending verification** and use **View profile** to check the donor identity. Sign out.
2. Register the generated recipient email with display name **Gate 1 Synthetic Recipient** and role **Recipient**. Sign in and create **Gate 1 Demo Kitchen**. Check **Pending verification** and the recipient profile. Leave the recipient signed in.
3. If either account already has an organisation or starts in a different verification state, start a new run with fresh synthetic emails.

## 3. Verify authorization, decisions and replay

In PowerShell window C, paste the following block. Enter the same demo passwords at the masked prompts. The script reads the mobile-created organisations, checks blocked access, approves both profiles using their current `expected_status` and `expected_version`, and tests a duplicate retry and a stale decision. It briefly suspends and reapproves the synthetic donor to check that a suspended organisation cannot edit a location. On success the donor is **Verified** at version 3 and the recipient is **Verified** at version 1.

```powershell
function Invoke-GateApi {
    param(
        [string]$Method, [string]$Path, [int]$Status,
        [hashtable]$Headers = @{}, [hashtable]$Body,
        [string]$ErrorCode
    )
    $request = @{
        Uri = "$api$Path"
        Method = $Method
        Headers = $Headers
        TimeoutSec = 10
        SkipHttpErrorCheck = $true
        ErrorAction = 'Stop'
    }
    if ($null -ne $Body) {
        $request.ContentType = 'application/json'
        $request.Body = ConvertTo-Json -InputObject $Body -Compress
    }
    try { $response = Invoke-WebRequest @request }
    catch { throw "$Method $Path failed to reach the local API." }
    if ([int]$response.StatusCode -ne $Status) {
        throw "$Method $Path returned HTTP $($response.StatusCode), expected $Status."
    }
    if ($Status -eq 204) { return }
    $result = $response.Content | ConvertFrom-Json
    if ($ErrorCode -and $result.error.code -ne $ErrorCode) {
        throw "$Method $Path did not return $ErrorCode."
    }
    return $result
}

function Get-GateSession([string]$Email) {
    $password = Read-Host "Demo password for $Email" -AsSecureString
    try {
        Invoke-GateApi -Method Post -Path '/auth/login' -Status 200 -Body @{
            email = $Email
            password = [System.Net.NetworkCredential]::new('', $password).Password
        }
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
    if ($Profile.verification_status -ne $State -or $Profile.verification_version -ne $Version) {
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
    'Passed: private location read returned HTTP 404; suspended write returned HTTP 409; replay preserved version; both organisations are verified.'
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
    Remove-Variable -Name donorSession,recipientSession,adminSession,session,donorAuth,recipientAuth,adminAuth,donorDecision -ErrorAction SilentlyContinue
}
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

Record the date, Android and Expo Go versions, health and readiness status, the three API **Passed** messages, both mobile verification labels, and the restoration, outage and logout outcomes. Share only those results. Stop the API and Metro with `Ctrl+C` when finished. Remove the two temporary forwards from window C if they are no longer in use.

```powershell
& $adb -d reverse --remove tcp:8000
& $adb -d reverse --remove tcp:8081
```

Gate 1 stays open until Amit personally confirms all required checks. A failed check should include the step and the safe status or error code.
