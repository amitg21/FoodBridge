# P2.4a owned location discovery acceptance

Use Windows PowerShell 5.1, existing local accounts and synthetic fixtures. Run the backend suite serially with exclusive access to the guarded disposable test schema. The live check uses two existing synthetic owners in distinct organisations and an existing synthetic administrator. It creates one synthetic location and retains it for future rediscovery. Keep the terminal transcript off and share only check outcomes.

## 1. Regression and schema checks

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -x --tb=short tests/test_locations.py tests/test_locations_mysql.py
if ($LASTEXITCODE -ne 0) { throw 'Location tests failed.' }
& $python -m pytest -x --tb=short
if ($LASTEXITCODE -ne 0) { throw 'Backend regression failed.' }
& $python -m alembic heads
if ($LASTEXITCODE -ne 0) { throw 'Source revision check failed.' }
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
npm test
if ($LASTEXITCODE -ne 0) { throw 'Mobile regression failed.' }
npm run typecheck
if ($LASTEXITCODE -ne 0) { throw 'Mobile typecheck failed.' }
npm run lint
if ($LASTEXITCODE -ne 0) { throw 'Mobile lint failed.' }

Set-Location '..'
git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Tracked whitespace check failed.' }
```

Expect source and disposable test head `0005`, no new upgrade operations, and a passing native backend suite including the MySQL snapshot test. The existing 28 mobile tests should pass.

## 2. Start the development API

Use a separate PowerShell window with the normal runtime configuration and keep FastAPI bound to loopback.

```powershell
Set-Location 'C:\Users\amitg\Projects\FoodBridge\backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

## 3. Verify scoped location discovery

Choose a synthetic donor or recipient owner whose organisation is PENDING or VERIFIED. The second synthetic owner must belong to a different organisation. If a location creation response is ambiguous, check the owner's list before another attempt. Labels may repeat, so a label alone cannot establish that an earlier creation succeeded.

```powershell
Add-Type -AssemblyName System.Net.Http -ErrorAction Stop
$handler = [System.Net.Http.HttpClientHandler]::new()
$handler.UseProxy = $false
$handler.AllowAutoRedirect = $false
$client = [System.Net.Http.HttpClient]::new($handler)
$client.Timeout = [TimeSpan]::FromSeconds(10)
$sessions = @()

function Invoke-LocationCheck {
    param([string]$Method, [string]$Path, [int]$Status, [string]$Access, [hashtable]$Body, [string]$ErrorCode)
    $request = [System.Net.Http.HttpRequestMessage]::new(
        [System.Net.Http.HttpMethod]::new($Method), "http://127.0.0.1:8000/api/v1$Path"
    )
    $response = $null
    try {
        if ($Access) {
            $request.Headers.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $Access)
        }
        if ($null -ne $Body) {
            $json = ConvertTo-Json -InputObject $Body -Compress -ErrorAction Stop
            $request.Content = [System.Net.Http.StringContent]::new($json, [Text.Encoding]::UTF8, 'application/json')
        }
        try {
            $response = $client.SendAsync($request).GetAwaiter().GetResult()
        } catch {
            throw 'The loopback API request could not be confirmed.'
        }
        if ([int]$response.StatusCode -ne $Status) {
            throw "Expected HTTP $Status but received HTTP $([int]$response.StatusCode)."
        }
        if ($Path -match '^/locations(?:\?|$)' -and $Method -eq 'GET' -and
            [string]$response.Headers.CacheControl -cne 'no-store') { throw 'Expected no-store.' }
        if ($Status -eq 204) { return }
        $raw = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        try {
            $data = ConvertFrom-Json -InputObject $raw -ErrorAction Stop
        } catch {
            throw 'The loopback API returned an invalid JSON response.'
        }
        if ($ErrorCode -and $data.error.code -cne $ErrorCode) { throw "Expected $ErrorCode." }
        $data
    } finally {
        if ($null -ne $response) { $response.Dispose() }
        $request.Dispose()
    }
}

function Start-LocationCheckSession([string]$Prompt) {
    $email = (Read-Host $Prompt).Trim()
    if ($email -notmatch '@example\.invalid$') { throw 'Use a synthetic fixture account.' }
    $secret = Read-Host 'Synthetic account password' -AsSecureString
    try {
        Invoke-LocationCheck -Method POST -Path '/auth/login' -Status 200 -Body @{
            email = $email
            password = [System.Net.NetworkCredential]::new('', $secret).Password
        }
    } finally {
        $secret.Dispose()
    }
}

try {
    foreach ($path in '/health', '/ready') {
        if ((Invoke-LocationCheck -Method GET -Path $path -Status 200).status -cne 'ok') {
            throw 'Health or readiness did not return ok.'
        }
    }
    'PASS health and readiness'
    $owner = Start-LocationCheckSession 'Synthetic owner email'
    $sessions += $owner
    $other = Start-LocationCheckSession 'Synthetic owner in another organisation'
    $sessions += $other
    $admin = Start-LocationCheckSession 'Synthetic administrator email'
    $sessions += $admin
    $scope = Invoke-LocationCheck -Method GET -Path '/users/me/organisation' -Status 200 -Access $owner.access_token
    $otherScope = Invoke-LocationCheck -Method GET -Path '/users/me/organisation' -Status 200 -Access $other.access_token
    if ($scope.membership_role -cne 'OWNER' -or $otherScope.membership_role -cne 'OWNER' -or
        $scope.organisation.id -eq $otherScope.organisation.id -or
        $scope.organisation.verification_status -notin @('PENDING', 'VERIFIED')) { throw 'Unexpected fixture membership.' }
    $null = Invoke-LocationCheck -Method GET -Path '/locations' -Status 403 -Access $admin.access_token -ErrorCode 'FORBIDDEN'
    $null = Invoke-LocationCheck -Method GET -Path '/locations' -Status 401 -ErrorCode 'INVALID_CREDENTIALS'
    $before = Invoke-LocationCheck -Method GET -Path '/locations' -Status 200 -Access $owner.access_token
    $otherBefore = Invoke-LocationCheck -Method GET -Path '/locations' -Status 200 -Access $other.access_token
    if ($before.limit -ne 20 -or $before.offset -ne 0 -or $before.total -ge 10000) {
        throw 'Unexpected page defaults or fixture size.'
    }
    $label = 'P2.4a synthetic ' + [guid]::NewGuid().ToString('N').Substring(0, 10)
    $created = Invoke-LocationCheck -Method POST -Path '/locations' -Status 201 -Access $owner.access_token -Body @{
        organisation_id = $scope.organisation.id
        label = $label
        address_private = 'Fictional location fixture'
        latitude = 0
        longitude = 0
    }
    $page = Invoke-LocationCheck -Method GET -Path '/locations?limit=1&offset=0' -Status 200 -Access $owner.access_token
    if ($page.limit -ne 1 -or $page.offset -ne 0 -or $page.total -ne ($before.total + 1) -or
        @($page.items).Count -ne 1 -or $page.items[0].id -cne $created.id -or $page.items[0].label -cne $label -or
        (($page.items[0].PSObject.Properties.Name | Sort-Object) -join ',') -cne 'id,label') {
        throw 'Owned discovery or minimal projection did not match.'
    }
    $pastEnd = Invoke-LocationCheck -Method GET -Path "/locations?limit=1&offset=$($page.total)" -Status 200 -Access $owner.access_token
    if (@($pastEnd.items).Count -ne 0 -or $pastEnd.total -ne $page.total -or $pastEnd.offset -ne $page.total) {
        throw 'The empty page did not preserve its scoped total.'
    }
    $null = Invoke-LocationCheck -Method GET -Path '/locations?limit=1&limit=2' -Status 422 -Access $owner.access_token -ErrorCode 'INVALID_INPUT'
    'PASS owned discovery, minimal projection, pagination and scoped total'

    $otherAfter = Invoke-LocationCheck -Method GET -Path '/locations' -Status 200 -Access $other.access_token
    if ($otherAfter.total -ne $otherBefore.total -or $created.id -in @($otherAfter.items.id)) {
        throw 'Cross-organisation isolation failed.'
    }
    $locationPath = "/locations/$($created.id)"
    $null = Invoke-LocationCheck -Method GET -Path $locationPath -Status 404 -Access $other.access_token -ErrorCode 'NOT_FOUND'
    $null = Invoke-LocationCheck -Method GET -Path $locationPath -Status 404 -Access $admin.access_token -ErrorCode 'NOT_FOUND'
    $private = Invoke-LocationCheck -Method GET -Path $locationPath -Status 200 -Access $owner.access_token
    if ($private.address_private -cne 'Fictional location fixture' -or $private.organisation_id -ne $scope.organisation.id) {
        throw 'The existing authorised detail projection did not match.'
    }
    'PASS cross-organisation isolation, administrator denial and private detail rules'
} finally {
    foreach ($session in $sessions) {
        try {
            $null = Invoke-LocationCheck -Method POST -Path '/auth/logout' -Status 204 -Access $session.access_token -Body @{
                refresh_token = $session.refresh_token
            }
        } catch {
            Write-Warning 'A synthetic session could not be revoked. Close this terminal to discard its credentials.'
        }
    }
    $client.Dispose()
    Remove-Variable -Name sessions,session,owner,other,admin,scope,otherScope,before,otherBefore,created,page,pastEnd,otherAfter,private,label,locationPath -ErrorAction SilentlyContinue
}
```

Stop the local API when finished. Record the regression and schema results separately from the three live PASS lines. P2.4 and Gate 2 remain open.

## Accepted result (2026-12-06)

The user ran native verification in Windows PowerShell 5.1 with Python 3.14.6, pytest 9.2.0 and MySQL 26.10.0. The initial native run stopped because the new location test module had not registered the existing organisation test fixture `world`. The explicit `from test_organisations_mysql import world as world` import restored discovery for all 16 MySQL cases using the existing guarded schema, synthetic accounts and cleanup.

| Verification | Accepted result |
|---|---|
| Focused location suite | 44 passed in 2.26 seconds, comprising 28 contract tests and 16 native MySQL integration tests. |
| Full backend regression | 644 passed in 19.54 seconds, including all 600 previous cases. |
| Schema | Source and disposable test schema reported `0005 (head)`. Alembic reported no new upgrade operations. |
| Backend quality | Ruff lint passed. All 58 Python files passed formatting. `pip check` found no broken requirements. |
| Mobile regression | 28 passed in 175.1474 ms, with zero failures, skips or cancellations. TypeScript and ESLint passed. The existing module-type warnings were non-fatal. |
| Repository | The user-run tracked whitespace check passed. |

The independent implementation review passed 382 non-MySQL cases in a temporary in-process ASGI harness. After the fixture correction, all 28 location contract cases passed again in that harness. Pytest resolved the fixture dependencies for each of the 16 location MySQL cases and collected 644 total cases. `WinError 10013` blocked the independent MySQL connection. The native regression and live loopback results come from the user's run.

| Live loopback check | Accepted result |
|---|---|
| Health and readiness | Both returned HTTP 200 with status `ok`. |
| Owned discovery, minimal projection, pagination and scoped total | One new synthetic location appeared first. The owning organisation's total increased by one, each collection item contained exactly `id` and `label`, and an empty page preserved the scoped total. Repeated parameters returned `422 INVALID_INPUT`. |
| Cross-organisation isolation, administrator denial and private detail rules | Foreign totals stayed unchanged and the new location stayed out of the foreign list. The administrator received 403 on the collection. Unauthenticated access returned 401. Foreign and administrator detail reads returned 404, and the owner retained access. The collection's no-store checks passed. |

The live transcript contains all three PASS lines and no session revocation warnings. The synthetic location remains available for later picker testing. Labels may repeat. Reconcile the scoped list before retrying an ambiguous location creation, which has no idempotency contract. Mobile discovery, the picker and allocation-based pickup disclosure remain pending. All fixtures are synthetic. P2.4 and Gate 2 remain open.
