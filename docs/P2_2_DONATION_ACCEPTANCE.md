# P2.2 donation API acceptance

Use Windows PowerShell 5.1, the local MySQL service, the existing database accounts and synthetic data. Keep the disposable test schema exclusive during regression. The API smoke test uses `foodbridge_dev` through the runtime account. It creates two synthetic donor organisations, one location per organisation and at most one donation. It ends with that donation cancelled and its history retained. Use fresh synthetic passwords and an existing synthetic administrator at `example.invalid`. Stop any terminal transcript and share only the check outcomes.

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
if ($LASTEXITCODE -ne 0) { throw 'Ruff format check failed.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed.' }

Set-Location '..\mobile'
npm.cmd test
if ($LASTEXITCODE -ne 0) { throw 'Mobile tests failed.' }
npm.cmd run typecheck
if ($LASTEXITCODE -ne 0) { throw 'Mobile typecheck failed.' }
npm.cmd run lint
if ($LASTEXITCODE -ne 0) { throw 'Mobile lint failed.' }
```

Expect Alembic `0005 (head)`, no new upgrade operations and passing real MySQL tests for replay, rollback and concurrent writes. The mobile suite should still pass 28 tests.

## 2. Start the local API

Use a separate terminal with normal development runtime settings.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

## 3. Verify the donation lifecycle

Open a second PowerShell 5.1 window and run the block below. It prompts privately for credentials and tests fresh publishing, scoped reads, attestation, cancellation and replay. In a login-throttling conflict, use a fresh run after the existing limiter window. For a failed check, record the error code and step without copying request or response contents.

```powershell
Add-Type -AssemblyName System.Net.Http -ErrorAction Stop
$p22Handler = [System.Net.Http.HttpClientHandler]::new()
$p22Handler.UseProxy = $false
$p22Handler.AllowAutoRedirect = $false
$p22Client = [System.Net.Http.HttpClient]::new($p22Handler)
$p22Client.Timeout = [TimeSpan]::FromSeconds(10)
$p22Base = 'http://127.0.0.1:8000/api/v1'
$p22Sessions = @()

function Invoke-P22 {
    param(
        [string]$Method, [string]$Path, [int]$Status,
        [hashtable]$Headers = @{}, [hashtable]$Body,
        [string]$ErrorCode
    )
    $methodObject = [System.Net.Http.HttpMethod]::new($Method)
    $request = [System.Net.Http.HttpRequestMessage]::new($methodObject, [uri]("$p22Base$Path"))
    $response = $null
    try {
        foreach ($entry in $Headers.GetEnumerator()) {
            $request.Headers.Add([string]$entry.Key, [string]$entry.Value)
        }
        if ($null -ne $Body) {
            $json = ConvertTo-Json -InputObject $Body -Depth 6 -Compress -ErrorAction Stop
            $request.Content = [System.Net.Http.StringContent]::new($json, [Text.Encoding]::UTF8, 'application/json')
        }
        $response = $p22Client.SendAsync($request).GetAwaiter().GetResult()
        $statusCode = [int]$response.StatusCode
        if ($statusCode -ne $Status) { throw "$Method $Path returned HTTP $statusCode, expected $Status." }
        $raw = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        if ($Status -eq 204) { return }
        $data = ConvertFrom-Json -InputObject $raw -ErrorAction Stop
        if ($ErrorCode -and $data.error.code -cne $ErrorCode) {
            throw "$Method $Path did not return $ErrorCode."
        }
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

function Start-P22Session([string]$Email, [switch]$NewDonor) {
    $secret = Read-Host "Synthetic password for $Email" -AsSecureString
    try {
        $credentials = @{
            email = $Email
            password = [System.Net.NetworkCredential]::new('', $secret).Password
        }
        if ($NewDonor) {
            $registration = $credentials + @{ display_name = 'P2.2 Synthetic Donor'; role = 'DONOR' }
            $null = Invoke-P22 -Method POST -Path '/auth/register' -Status 201 -Body $registration
        }
        (Invoke-P22 -Method POST -Path '/auth/login' -Status 200 -Body $credentials).Data
    } finally {
        $secret.Dispose()
    }
}

function Get-P22Utc([datetime]$Value) {
    $Value.ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.ffffff'Z'", [Globalization.CultureInfo]::InvariantCulture)
}

try {
    foreach ($endpoint in '/health', '/ready') {
        $status = (Invoke-P22 -Method GET -Path $endpoint -Status 200).Data
        if ($status.status -cne 'ok') { throw "$endpoint did not report status ok." }
    }
    'PASS health and readiness'
    $adminEmail = Read-Host 'Existing synthetic administrator email'
    if ($adminEmail -notmatch '@example\.invalid$') { throw 'Use a synthetic administrator.' }
    $admin = Start-P22Session -Email $adminEmail
    $p22Sessions += $admin
    $adminHeaders = @{ Authorization = "Bearer $($admin.access_token)" }
    $run = [guid]::NewGuid().ToString('N').Substring(0, 10)
    $donors = @()
    foreach ($index in 1..2) {
        $donor = Start-P22Session -Email "p22-donor-$run-$index@example.invalid" -NewDonor
        $p22Sessions += $donor
        $headers = @{ Authorization = "Bearer $($donor.access_token)" }
        $org = (Invoke-P22 -Method POST -Path '/organisations' -Status 201 -Headers $headers -Body @{
            name = "P2.2 Synthetic Pantry $run $index"; type = 'DONOR'
        }).Data
        $decisionKey = $adminHeaders + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
        $null = Invoke-P22 -Method POST -Path "/organisations/$($org.id)/verify" -Status 200 -Headers $decisionKey -Body @{
            action = 'APPROVE'; expected_status = $org.verification_status
            expected_version = $org.verification_version; reason = 'REVIEW_COMPLETED'
        }
        $location = (Invoke-P22 -Method POST -Path '/locations' -Status 201 -Headers $headers -Body @{
            organisation_id = $org.id; label = 'Synthetic location'
            address_private = 'Synthetic address fixture'; latitude = 0; longitude = 0
        }).Data
        $donors += [pscustomobject]@{ Headers = $headers; LocationId = $location.id }
    }
    $owner = $donors[0].Headers
    $other = $donors[1].Headers
    $createKey = $owner + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    $stopKey = $owner + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    $now = [DateTime]::UtcNow
    $inputBody = @{
        location_id = $donors[0].LocationId; food_name = 'Synthetic dish'
        category = 'COOKED_VEG'; total_servings = 10
        preparation_at = Get-P22Utc ($now.AddMinutes(-2))
        collection_deadline = Get-P22Utc ($now.AddHours(1))
        safety = @{
            storage_requirement = 'HOT_CONTROLLED'; handling_declaration = 'Synthetic declaration'
            allergen_codes = @(); allergens_known = $false; attested = $true
        }
    }
    $receipt = Invoke-P22 -Method POST -Path '/donations' -Status 201 -Headers $createKey -Body $inputBody
    $path = "/donations/$($receipt.Data.id)"
    if ($receipt.Replayed -cne 'false' -or $receipt.Location -cne "/api/v1$path") {
        throw 'Creation receipt headers differ from the contract.'
    }
    $detail = (Invoke-P22 -Method GET -Path $path -Status 200 -Headers $owner).Data
    if ($detail.created_at -ne $receipt.Data.created_at -or $detail.safety.donor_attested_at -ne $detail.created_at) {
        throw 'Creation and declaration timestamps differ.'
    }
    if ($detail.safety.allergens_known -ne $false -or @($detail.safety.allergen_codes).Count -ne 0) {
        throw 'Unknown allergens were not preserved.'
    }
    $null = Invoke-P22 -Method GET -Path $path -Status 404 -Headers $other -ErrorCode 'NOT_FOUND'
    $null = Invoke-P22 -Method PATCH -Path $path -Status 404 -Headers $other -Body @{ total_servings = 11 } -ErrorCode 'NOT_FOUND'
    $null = Invoke-P22 -Method PATCH -Path $path -Status 404 -Headers $owner -Body @{ location_id = $donors[1].LocationId } -ErrorCode 'NOT_FOUND'
    $adminView = (Invoke-P22 -Method GET -Path $path -Status 200 -Headers $adminHeaders).Data
    if ($null -ne $adminView.safety.handling_declaration) { throw 'Admin detail exposed the declaration text.' }
    $list = (Invoke-P22 -Method GET -Path '/donations?limit=1&lifecycle=OPEN&category=COOKED_VEG' -Status 200 -Headers $owner).Data
    if ($list.total -ne 1 -or $list.items[0].id -ne $detail.id -or
        $list.items[0].safety.PSObject.Properties.Name -contains 'handling_declaration') { throw 'List scope or projection failed.' }
    foreach ($view in $detail, $adminView, $list.items[0]) {
        if (@($view.PSObject.Properties.Name | Where-Object { $_ -in 'address_private', 'latitude', 'longitude', 'label' }).Count) {
            throw 'Donation response exposed private location fields.'
        }
    }
    'PASS scoped reads, counts and privacy'

    $null = Invoke-P22 -Method PATCH -Path $path -Status 422 -Headers $owner -Body @{ food_name = 'Updated synthetic dish' } -ErrorCode 'INVALID_INPUT'
    $quantity = (Invoke-P22 -Method PATCH -Path $path -Status 200 -Headers $owner -Body @{ total_servings = 12 }).Data
    if ($quantity.available_servings -ne 12 -or $quantity.safety.donor_attested_at -ne $detail.safety.donor_attested_at) {
        throw 'A quantity edit changed the attestation or returned the wrong balance.'
    }
    $editBody = @{ food_name = 'Updated synthetic dish'; safety = @{ attested = $true } }
    $edited = (Invoke-P22 -Method PATCH -Path $path -Status 200 -Headers $owner -Body $editBody).Data
    if ($edited.updated_at -ne $edited.safety.donor_attested_at) { throw 'Edit and attestation timestamps differ.' }
    $noOp = (Invoke-P22 -Method PATCH -Path $path -Status 200 -Headers $owner -Body @{ food_name = 'Updated synthetic dish' }).Data
    if ($noOp.updated_at -ne $edited.updated_at -or $noOp.safety.donor_attested_at -ne $edited.safety.donor_attested_at) {
        throw 'A no-op changed timestamps.'
    }
    'PASS requested attestation and no-op behavior'

    $stopped = Invoke-P22 -Method POST -Path "$path/cancel" -Status 200 -Headers $stopKey -Body @{}
    $cancelReplay = Invoke-P22 -Method POST -Path "$path/cancel" -Status 200 -Headers $stopKey -Body @{}
    $createReplay = Invoke-P22 -Method POST -Path '/donations' -Status 201 -Headers $createKey -Body $inputBody
    if ($stopped.Replayed -cne 'false' -or $cancelReplay.Replayed -cne 'true' -or
        $createReplay.Replayed -cne 'true' -or $cancelReplay.Raw -cne $stopped.Raw -or
        $createReplay.Raw -cne $receipt.Raw) { throw 'Receipt replay did not match the original.' }
    $final = (Invoke-P22 -Method GET -Path $path -Status 200 -Headers $owner).Data
    if ($final.lifecycle -cne 'CANCELLED' -or $final.updated_at -ne $stopped.Data.cancelled_at -or
        $final.available_servings -ne 12) { throw 'Cancellation state, time or quantity differs from the receipt.' }
    $newStopKey = $owner + @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
    $null = Invoke-P22 -Method POST -Path "$path/cancel" -Status 409 -Headers $newStopKey -Body @{} -ErrorCode 'DONATION_STATE_CONFLICT'
    $conflict = $inputBody.Clone()
    $conflict.total_servings = 8
    $null = Invoke-P22 -Method POST -Path '/donations' -Status 409 -Headers $createKey -Body $conflict -ErrorCode 'IDEMPOTENCY_CONFLICT'
    'PASS cancellation, exact replay and key conflicts'
} finally {
    foreach ($session in $p22Sessions) {
        try {
            $null = Invoke-P22 -Method POST -Path '/auth/logout' -Status 204 -Headers @{
                Authorization = "Bearer $($session.access_token)"
            } -Body @{ refresh_token = $session.refresh_token }
        } catch {
            Write-Warning 'A synthetic session could not be revoked. Close this terminal to discard the tokens.'
        }
    }
    $p22Client.Dispose()
    Remove-Variable -Name p22Sessions,session,admin,donor,headers,adminHeaders,decisionKey,donors,owner,other,createKey,stopKey,newStopKey -ErrorAction SilentlyContinue
}
```

Stop the development API when finished. Record the backend and mobile test totals, Alembic results and four smoke-check outcomes.

## Accepted result (2026-12-05)

The user ran the full local verification in Windows PowerShell 5.1 with Python 3.14.6, pytest 9.2.0 and native MySQL 26.10.0. These are user-executed results. Windows socket error `10013` blocked live MySQL verification in the Codex session.

| Check | Result |
|---|---|
| Backend regression | 420 passed in 12.12 seconds. All 95 P2.2 tests passed, including 45 contract tests and 50 MySQL integration tests. All prior backend regression tests passed. |
| Test schema | `0005 (head)`. Alembic reported `No new upgrade operations detected`. |
| Backend quality | Ruff lint passed. All 50 Python files were formatted. `pip check` found no broken requirements. |
| Mobile regression | 28 passed in 191.4399 ms, with zero failures, cancellations or skips. TypeScript and ESLint passed with zero allowed ESLint warnings. `MODULE_TYPELESS_PACKAGE_JSON` warnings from the test runner were non-fatal. |
| Git | The user-run tracked-file whitespace check passed. |

| Live smoke group | Result |
|---|---|
| Health and readiness | Both endpoints returned HTTP 200 with status `ok`. |
| Scoped reads, counts and privacy | Synthetic administrator authentication, verification of two synthetic donor organisations and location creation succeeded. The donation returned HTTP 201 with the expected headers and matching timestamps. Unknown allergens were preserved. Cross-organisation detail, editing and location reassignment returned 404. Administrator redaction, list totals, filters and privacy checks passed. |
| Attestation and no-op behavior | Changing the food name without attestation returned 422. Quantity-only editing raised arithmetic available servings from 10 to 12 and preserved attestation. A food-related edit with fresh attestation succeeded. A no-op preserved timestamps. |
| Cancellation, exact replay and key conflicts | Cancellation succeeded. Both creation and cancellation replay bodies matched their respective originals exactly, and replay headers matched the contract. A fresh cancellation key returned the expected 409 state conflict. Reusing the creation key with a different quantity returned the expected 409 idempotency conflict. |

The synthetic donation finished `CANCELLED` with arithmetic `available_servings` of 12. Its history is retained. The run emitted no session revocation warnings.
