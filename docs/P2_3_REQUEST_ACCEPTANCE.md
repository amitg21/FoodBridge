# P2.3 recipient request API acceptance

Use Windows PowerShell 5.1 and the existing local MySQL accounts. Run the backend regression serially with exclusive access to the guarded disposable test schema. The live smoke test uses the loopback development API and creates two synthetic recipient organisations, three synthetic locations and at most three requests. A successful run leaves all three requests cancelled and their history intact. Close any terminal transcript before starting and share only check outcomes.

## 1. Regression and schema checks

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -x --tb=short
if ($LASTEXITCODE -ne 0) { throw 'Backend regression failed.' }
& $python -m alembic -x target=test current --check-heads
if ($LASTEXITCODE -ne 0) { throw 'Test revision check failed.' }
& $python -m alembic -x target=test check
if ($LASTEXITCODE -ne 0) { throw 'Test schema comparison failed.' }
& $python -m ruff check .
if ($LASTEXITCODE -ne 0) { throw 'Ruff lint failed.' }
& $python -m ruff format --check .
if ($LASTEXITCODE -ne 0) { throw 'Ruff formatting check failed.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed.' }

Set-Location '..\mobile'
npm.cmd test
if ($LASTEXITCODE -ne 0) { throw 'Mobile tests failed.' }
npm.cmd run typecheck
if ($LASTEXITCODE -ne 0) { throw 'Mobile typecheck failed.' }
npm.cmd run lint
if ($LASTEXITCODE -ne 0) { throw 'Mobile lint failed.' }

Set-Location '..'
git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Tracked whitespace check failed.' }
```

Expect revision `0005 (head)`, no new upgrade operations, passing MySQL transaction and race tests, and all prior backend and mobile regressions passing.

## 2. Start the loopback API

Use a separate terminal with the normal development runtime configuration.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

## 3. Verify the request lifecycle

Run this block in a second PowerShell 5.1 terminal. Use the existing synthetic administrator and enter fresh synthetic passwords privately. For a failed check, record the check name and status or error code alone.

```powershell
Add-Type -AssemblyName System.Net.Http -ErrorAction Stop
$p23Handler = [System.Net.Http.HttpClientHandler]::new()
$p23Handler.UseProxy = $false
$p23Handler.AllowAutoRedirect = $false
$p23Client = [System.Net.Http.HttpClient]::new($p23Handler)
$p23Client.Timeout = [TimeSpan]::FromSeconds(10)
$p23Base = 'http://127.0.0.1:8000/api/v1'
$p23Sessions = @()

function Invoke-P23 {
    param(
        [string]$Method, [string]$Path, [int]$Status,
        [hashtable]$Headers = @{}, [hashtable]$Body, [string]$ErrorCode
    )
    $request = [System.Net.Http.HttpRequestMessage]::new(
        [System.Net.Http.HttpMethod]::new($Method), [uri]("$p23Base$Path")
    )
    $response = $null
    try {
        foreach ($entry in $Headers.GetEnumerator()) {
            $request.Headers.Add([string]$entry.Key, [string]$entry.Value)
        }
        if ($null -ne $Body) {
            $json = ConvertTo-Json -InputObject $Body -Depth 6 -Compress -ErrorAction Stop
            $request.Content = [System.Net.Http.StringContent]::new($json, [Text.Encoding]::UTF8, 'application/json')
        }
        $response = $p23Client.SendAsync($request).GetAwaiter().GetResult()
        $actual = [int]$response.StatusCode
        if ($actual -ne $Status) { throw "$Method returned HTTP $actual, expected $Status." }
        if ($Status -eq 204) { return }
        $raw = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        $data = ConvertFrom-Json -InputObject $raw -ErrorAction Stop
        if ($ErrorCode -and $data.error.code -cne $ErrorCode) { throw "$Method did not return $ErrorCode." }
        $replayed = $null
        if ($response.Headers.Contains('Idempotency-Replayed')) {
            $replayed = $response.Headers.GetValues('Idempotency-Replayed') -join ','
        }
        [pscustomobject]@{ Data = $data; Raw = $raw; Location = [string]$response.Headers.Location; Replayed = $replayed }
    } finally {
        if ($null -ne $response) { $response.Dispose() }
        $request.Dispose()
    }
}

function Start-P23Session([string]$Email, [switch]$NewRecipient) {
    $secret = Read-Host 'Synthetic account password' -AsSecureString
    try {
        $credentials = @{
            email = $Email
            password = [System.Net.NetworkCredential]::new('', $secret).Password
        }
        if ($NewRecipient) {
            $registration = $credentials + @{ display_name = 'P2.3 Synthetic Recipient'; role = 'RECIPIENT' }
            $null = Invoke-P23 -Method POST -Path '/auth/register' -Status 201 -Body $registration
        }
        (Invoke-P23 -Method POST -Path '/auth/login' -Status 200 -Body $credentials).Data
    } finally {
        $secret.Dispose()
    }
}

function New-P23Key([hashtable]$Headers) {
    $Headers + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
}

function New-P23Location([string]$Organisation, [hashtable]$Headers) {
    (Invoke-P23 -Method POST -Path '/locations' -Status 201 -Headers $Headers -Body @{
        organisation_id = $Organisation; label = 'Synthetic private location'
        address_private = 'Synthetic private address'; latitude = 0; longitude = 0
    }).Data.id
}

function Get-P23Utc([datetime]$Value) {
    $Value.ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.ffffff'Z'", [Globalization.CultureInfo]::InvariantCulture)
}

try {
    foreach ($endpoint in '/health', '/ready') {
        if ((Invoke-P23 -Method GET -Path $endpoint -Status 200).Data.status -cne 'ok') {
            throw 'Health or readiness did not report ok.'
        }
    }
    'PASS health and readiness'

    $adminEmail = (Read-Host 'Existing synthetic administrator email').Trim()
    if ($adminEmail -notmatch '@example\.invalid$') { throw 'Use a synthetic administrator.' }
    $admin = Start-P23Session -Email $adminEmail
    $p23Sessions += $admin
    $adminHeaders = @{ Authorization = "Bearer $($admin.access_token)" }
    $run = [guid]::NewGuid().ToString('N').Substring(0, 10)
    $recipients = @()
    foreach ($index in 1..2) {
        $session = Start-P23Session -Email "p23-recipient-$run-$index@example.invalid" -NewRecipient
        $p23Sessions += $session
        $headers = @{ Authorization = "Bearer $($session.access_token)" }
        $org = (Invoke-P23 -Method POST -Path '/organisations' -Status 201 -Headers $headers -Body @{
            name = "P2.3 Synthetic Recipient $run $index"; type = 'RECIPIENT'
        }).Data
        $decisionKey = New-P23Key $adminHeaders
        $null = Invoke-P23 -Method POST -Path "/organisations/$($org.id)/verify" -Status 200 -Headers $decisionKey -Body @{
            action = 'APPROVE'; expected_status = $org.verification_status
            expected_version = $org.verification_version; reason = 'REVIEW_COMPLETED'
        }
        $recipients += [pscustomobject]@{
            Headers = $headers; Organisation = $org.id; Location = (New-P23Location $org.id $headers)
        }
    }
    $owner = $recipients[0].Headers
    $other = $recipients[1].Headers
    $origin = $recipients[0].Location
    $destination = New-P23Location $recipients[0].Organisation $owner
    $now = [datetime]::UtcNow
    $distance = [decimal]::Parse('99999.999', [Globalization.CultureInfo]::InvariantCulture)
    $body = @{
        location_id = $origin; requested_servings = 20; capacity_servings = 12; urgency = 'HIGH'
        accepted_categories = @('FRESH_PRODUCE', 'COOKED_VEG')
        supported_storage = @('CHILLED', 'AMBIENT'); excluded_allergens = @()
        availability_start = Get-P23Utc $now.AddMinutes(-5)
        availability_end = Get-P23Utc $now.AddHours(2)
        max_distance_km = $distance
    }
    $createKey = New-P23Key $owner
    $first = Invoke-P23 -Method POST -Path '/requests' -Status 201 -Headers $createKey -Body $body
    $path = "/requests/$($first.Data.id)"
    if ($first.Location -cne "/api/v1$path" -or $first.Replayed -cne 'false' -or $first.Data.lifecycle -cne 'OPEN') {
        throw 'Creation receipt did not match the contract.'
    }
    $detail = Invoke-P23 -Method GET -Path $path -Status 200 -Headers $owner
    $adminView = Invoke-P23 -Method GET -Path $path -Status 200 -Headers $adminHeaders
    if ($detail.Raw -cne $adminView.Raw -or $detail.Raw -match 'address_private|latitude|longitude|sanitized_metadata|Synthetic private') {
        throw 'The restricted projection did not match.'
    }
    if ($detail.Raw -notmatch '"max_distance_km"\s*:\s*99999\.999(?=[,}])' -or
        $detail.Data.created_at -cne $first.Data.created_at -or $detail.Data.remaining_capacity_servings -ne 12) {
        throw 'Distance, timestamp or capacity did not round-trip.'
    }
    $null = Invoke-P23 -Method GET -Path $path -Status 404 -Headers $other -ErrorCode 'NOT_FOUND'
    $null = Invoke-P23 -Method GET -Path "/locations/$origin" -Status 404 -Headers $adminHeaders -ErrorCode 'NOT_FOUND'
    $page = (Invoke-P23 -Method GET -Path '/requests?lifecycle=OPEN&urgency=HIGH' -Status 200 -Headers $owner).Data
    if ($page.total -ne 1 -or $page.items[0].id -cne $first.Data.id) { throw 'Scoped page did not match.' }
    'PASS scoped reads, privacy and numeric distance'

    $null = Invoke-P23 -Method POST -Path '/requests' -Status 409 -Headers (New-P23Key $owner) -Body $body -ErrorCode 'OPEN_REQUEST_CONFLICT'
    $null = Invoke-P23 -Method PATCH -Path $path -Status 404 -Headers $owner -Body @{
        location_id = $recipients[1].Location
    } -ErrorCode 'NOT_FOUND'
    $secondBody = $body.Clone()
    $secondBody.location_id = $destination
    $second = Invoke-P23 -Method POST -Path '/requests' -Status 201 -Headers (New-P23Key $owner) -Body $secondBody
    $secondPath = "/requests/$($second.Data.id)"
    $null = Invoke-P23 -Method PATCH -Path $path -Status 409 -Headers $owner -Body @{
        location_id = $destination
    } -ErrorCode 'OPEN_REQUEST_CONFLICT'
    $unchanged = Invoke-P23 -Method GET -Path $path -Status 200 -Headers $owner
    if ($unchanged.Raw -cne $detail.Raw) { throw 'The failed move changed the request.' }
    $null = Invoke-P23 -Method POST -Path "$secondPath/cancel" -Status 200 -Headers (New-P23Key $owner) -Body @{}
    $moved = Invoke-P23 -Method PATCH -Path $path -Status 200 -Headers $owner -Body @{
        location_id = $destination; requested_servings = 24; capacity_servings = 16
    }
    if ($moved.Data.location_id -cne $destination -or $moved.Data.remaining_capacity_servings -ne 16) {
        throw 'Reassignment or demand and capacity edit failed.'
    }
    $noOp = Invoke-P23 -Method PATCH -Path $path -Status 200 -Headers $owner -Body @{
        accepted_categories = @('COOKED_VEG', 'FRESH_PRODUCE')
        supported_storage = @('AMBIENT', 'CHILLED')
        max_distance_km = $distance
    }
    if ($noOp.Raw -cne $moved.Raw) { throw 'Canonical no-op changed the response.' }
    'PASS slot conflict, reassignment, quantities and no-op'

    $reused = Invoke-P23 -Method POST -Path '/requests' -Status 201 -Headers (New-P23Key $owner) -Body $body
    $reusedPath = "/requests/$($reused.Data.id)"
    $stopKey = New-P23Key $owner
    $cancel = Invoke-P23 -Method POST -Path "$path/cancel" -Status 200 -Headers $stopKey -Body @{}
    $replayedCreate = Invoke-P23 -Method POST -Path '/requests' -Status 201 -Headers $createKey -Body $body
    $replayedCancel = Invoke-P23 -Method POST -Path "$path/cancel" -Status 200 -Headers $stopKey -Body @{}
    if ($replayedCreate.Raw -cne $first.Raw -or $replayedCreate.Location -cne $first.Location -or
        $replayedCreate.Replayed -cne 'true' -or $cancel.Replayed -cne 'false' -or
        $replayedCancel.Raw -cne $cancel.Raw -or $replayedCancel.Replayed -cne 'true') {
        throw 'An immutable receipt did not replay exactly.'
    }
    $null = Invoke-P23 -Method POST -Path "$path/cancel" -Status 409 -Headers (New-P23Key $owner) -Body @{} -ErrorCode 'REQUEST_STATE_CONFLICT'
    $null = Invoke-P23 -Method POST -Path "$reusedPath/cancel" -Status 200 -Headers (New-P23Key $owner) -Body @{}
    $history = (Invoke-P23 -Method GET -Path '/requests?lifecycle=CANCELLED' -Status 200 -Headers $owner).Data
    if ($history.total -ne 3) { throw 'All three synthetic requests must finish cancelled.' }
    'PASS slot reuse, cancellation and exact replay'
} finally {
    foreach ($session in $p23Sessions) {
        try {
            $null = Invoke-P23 -Method POST -Path '/auth/logout' -Status 204 -Headers @{
                Authorization = "Bearer $($session.access_token)"
            } -Body @{ refresh_token = $session.refresh_token }
        } catch {
            Write-Warning 'A synthetic session could not be revoked. Close this terminal to discard its tokens.'
        }
    }
    $p23Client.Dispose()
    Remove-Variable -Name p23Sessions,session,admin,headers,adminHeaders,decisionKey,recipients,owner,other,createKey,stopKey -ErrorAction SilentlyContinue
}
```

Stop the local API when finished. Record the backend and mobile totals, schema checks and four smoke-check outcomes. P2.3 acceptance and Gate 2 remain separate.

## Accepted result (2026-12-06)

The user confirmed that the full local backend and mobile regressions, Alembic checks and repository checks passed. The regression summary and timings were unavailable after the terminal was closed. The reviewed backend suite collects 600 cases, including 131 P2.3 contract cases and 49 P2.3 MySQL cases. The implementation review independently passed all 354 non-MySQL cases using an in-process ASGI harness, all 28 mobile tests, TypeScript, ESLint, Ruff lint and formatting, and `pip check`. Windows socket error `10013` blocked the review session's MySQL connections. The live Alembic and MySQL results are user-confirmed.

| Live loopback check | Result |
|---|---|
| Health and readiness | Both returned HTTP 200 with status `ok`. |
| Scoped reads, privacy and numeric distance | Verified recipients could create requests. Owner and administrator projections matched without private location fields. Cross-organisation detail and administrator access to the private location returned 404. Numeric distance and receipt timestamp round-tripped. |
| Slot conflict, reassignment, quantities and no-op | Duplicate OPEN creation and an occupied move returned 409. A foreign location returned 404. Cancellation freed the destination, a subsequent move updated demand and capacity, and a canonical no-op preserved the response. |
| Slot reuse, cancellation and exact replay | The original slot was reusable. Creation and cancellation receipt bodies, timestamps and replay headers matched the contract. A new key on a cancelled request returned the expected 409. All three synthetic requests ended `CANCELLED` with history retained. |

The transcript showed all four PASS lines and no session cleanup warnings. P2.3 uses the existing revision `0005` and restricted MySQL accounts. Gate 2 remains open.
