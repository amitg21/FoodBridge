param([switch]$InspectGrants, [string]$ApplyFrom)

& {
    $ErrorActionPreference = 'Stop'
    $repo = Split-Path -Parent $PSScriptRoot
    $backend = Join-Path $repo 'backend'
    $python = Join-Path $backend '.venv\Scripts\python.exe'
    $mysqldump = 'C:\Program Files\MySQL\MySQL Server 26.10\bin\mysqldump.exe'

    function Invoke-Evidence([string]$Operation, [string]$Folder) {
        if ($Folder) { & $python -m app.cli.showcase_geography_migration $Operation --folder $Folder }
        else { & $python -m app.cli.showcase_geography_migration $Operation }
        if ($LASTEXITCODE -ne 0) { throw "Revision 0010 evidence step failed: $Operation." }
    }

    Push-Location -LiteralPath $backend
    try {
        Invoke-Evidence 'inspect'
        if ($InspectGrants) { return }

        $root = Get-Item -LiteralPath 'C:\Users\amitg\FoodBridgeBackups'
        $sidType = [System.Security.Principal.SecurityIdentifier]
        $operator = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        $allowed = @($operator, 'S-1-5-18', 'S-1-5-32-544')
        function Assert-ProtectedDirectory($item) {
            if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw 'Expected a protected local directory.'
            }
            $acl = Get-Acl -LiteralPath $item.FullName
            if ($acl.GetOwner($sidType).Value -notin $allowed -or
                @($acl.GetAccessRules($true, $true, $sidType) | Where-Object {
                    $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -notin $allowed
                }).Count -gt 0) { throw 'Review access to the protected backup directory.' }
        }
        Assert-ProtectedDirectory $root
        if (Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue) {
            throw 'Stop the FoodBridge API before preparing or applying the development migration.'
        }
        if ((Read-Host 'Stop all FoodBridge development writers and transcripts, then type WRITERS STOPPED') -cne 'WRITERS STOPPED') {
            throw 'Writers may still be running.'
        }

        if (-not $ApplyFrom) {
            $folder = New-Item -ItemType Directory -Path (Join-Path $root.FullName ('foodbridge-dev-0010-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')))
            Assert-ProtectedDirectory $folder
            $dump = Join-Path $folder.FullName 'foodbridge-dev-0009.sql'
            Invoke-Evidence 'capture' $folder.FullName
            & $mysqldump --no-defaults --no-login-paths --protocol=TCP --host=127.0.0.1 --port=3306 `
                --user=foodbridge_migrate --password --default-character-set=utf8mb4 --single-transaction --quick `
                --no-tablespaces --set-gtid-purged=OFF --skip-triggers --skip-masking-policies --skip-column-statistics `
                --skip-extended-insert --hex-blob --order-by-primary "--result-file=$dump" foodbridge_dev
            if ($LASTEXITCODE -ne 0) { throw 'The backup failed and has not been verified.' }
            Invoke-Evidence 'check-backup' $folder.FullName
            Write-Host "Prepared evidence directory: $($folder.FullName)"
            return
        }

        $folder = Get-Item -LiteralPath $ApplyFrom
        Assert-ProtectedDirectory $folder
        if ($folder.Parent.FullName -ne $root.FullName -or $folder.Name -notlike 'foodbridge-dev-0010-*') {
            throw 'Use the exact prepared 0010 evidence directory.'
        }
        $reviewed = [IO.File]::ReadAllText((Join-Path $repo 'docs\showcase-0009-to-0010.sql')).Replace("`r`n", "`n").TrimEnd()
        $rendered = & $python -m alembic upgrade '0009:0010' --sql
        if ($LASTEXITCODE -ne 0 -or ($rendered -join "`n").TrimEnd() -cne $reviewed) {
            throw 'The revision does not match the reviewed migration SQL.'
        }
        $attempt = Join-Path $root.FullName 'foodbridge-dev-0010-ddl.attempt'
        if (Test-Path -LiteralPath $attempt) { throw 'A previous DDL attempt exists. Inspect the schema and evidence before retrying.' }
        $migrationPassword = Read-Host 'Local migration account password for Alembic' -AsSecureString
        Invoke-Evidence 'pre-ddl' $folder.FullName
        $marker = [IO.File]::Open($attempt, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
        try {
            $bytes = [Text.Encoding]::UTF8.GetBytes($folder.FullName)
            $marker.Write($bytes, 0, $bytes.Length)
            $marker.Flush($true)
        } finally { $marker.Dispose() }

        $values = @{ DB_HOST = '127.0.0.1'; DB_PORT = '3306'; DB_NAME = 'foodbridge_dev'; DB_USER = 'foodbridge_migrate' }
        $previous = @{}
        foreach ($name in @($values.Keys) + @('DB_PASSWORD')) { $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
        try {
            foreach ($name in $values.Keys) { [Environment]::SetEnvironmentVariable($name, $values[$name], 'Process') }
            $password = [Net.NetworkCredential]::new('', $migrationPassword).Password
            [Environment]::SetEnvironmentVariable('DB_PASSWORD', $password, 'Process')
            & $python -m alembic -x target=app upgrade 0010
            if ($LASTEXITCODE -ne 0) { throw 'DDL failed. Leave writers stopped and inspect the attempt.' }
        } finally {
            foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') }
            $password = $null
            $migrationPassword.Dispose()
        }
        Invoke-Evidence 'verify' $folder.FullName
    } finally { Pop-Location }
}
