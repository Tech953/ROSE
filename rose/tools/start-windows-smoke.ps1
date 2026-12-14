# Smoke-test the Windows play path: start Start-Windows.bat, wait for the host,
# check the printed startup text and the served launcher page, then stop it.
# The launcher opens the default browser for a player. BROWSER points at a
# command that exits, so this check does not open a window. Use -Port to run
# beside a host that already holds the default port.
param([int]$Port = 8778)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent (Split-Path -Parent $PSCommandPath)
$launcher = Join-Path $root 'Start-Windows.bat'
$base = "http://127.0.0.1:$Port"
$temp = Join-Path ([System.IO.Path]::GetTempPath()) ("rose-start-smoke-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $temp | Out-Null
$outFile = Join-Path $temp 'launcher.out'
$errFile = Join-Path $temp 'launcher.err'
$dataDir = Join-Path $temp 'localappdata'
$savedLocalAppData = $env:LOCALAPPDATA
$savedBrowser = $env:BROWSER
$process = $null
$passed = $false

function Read-LauncherLog {
    $text = ''
    if (Test-Path $outFile) { $text += (Get-Content $outFile -Raw -ErrorAction SilentlyContinue) }
    if (Test-Path $errFile) { $text += (Get-Content $errFile -Raw -ErrorAction SilentlyContinue) }
    return $text
}

try {
    if (-not (Test-Path $launcher)) { throw "Start-Windows.bat is missing at $launcher" }

    $probe = New-Object System.Net.Sockets.TcpClient
    try {
        $connected = $probe.ConnectAsync('127.0.0.1', $Port).Wait(500)
    } catch {
        $connected = $false
    } finally {
        $probe.Close()
    }
    if ($connected) { throw "Port $Port is already in use. Stop the other Rose host before this smoke test." }

    New-Item -ItemType Directory -Path $dataDir | Out-Null
    $env:LOCALAPPDATA = $dataDir
    $env:BROWSER = 'cmd.exe /c exit 0'
    $launcherArgs = @('/d', '/c', '.\Start-Windows.bat')
    if ($Port -ne 8778) { $launcherArgs += @('--port', $Port) }
    $process = Start-Process -FilePath $env:ComSpec -ArgumentList $launcherArgs -WorkingDirectory $root -RedirectStandardOutput $outFile -RedirectStandardError $errFile -PassThru

    $deadline = (Get-Date).AddSeconds(60)
    $health = $null
    while ((Get-Date) -lt $deadline) {
        if ($process.HasExited) {
            $process.Refresh()
            throw "Start-Windows.bat exited early with code $($process.ExitCode).`n$(Read-LauncherLog)"
        }
        try {
            $health = Invoke-RestMethod -Uri "$base/health" -TimeoutSec 2
            break
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    if ($null -eq $health) { throw "Rose did not answer $base/health within 60 seconds.`n$(Read-LauncherLog)" }
    if (-not $health.ok -or $health.game -ne 'Rose') { throw "Unexpected health response: $($health | ConvertTo-Json -Compress)" }

    Push-Location $root
    try {
        $version = $null
        if (Get-Command py -ErrorAction SilentlyContinue) {
            $version = (& py -3 -c "import engine; print(engine.VERSION)" 2>$null)
        }
        if (-not $version) {
            if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw 'Neither py nor python is on PATH.' }
            $version = (& python -c "import engine; print(engine.VERSION)" 2>$null)
        }
        $version = ($version -join '').Trim()
        if (-not $version) { throw 'Python could not read engine.VERSION.' }
    } finally {
        Pop-Location
    }
    if ($health.version -ne $version) { throw "Health reports version $($health.version), expected $version." }

    $page = Invoke-WebRequest -Uri "$base/" -UseBasicParsing -TimeoutSec 10
    if ($page.StatusCode -ne 200 -or $page.Content -notmatch 'id="launcher"') { throw 'The launcher page did not load from the started host.' }

    $db = Join-Path $dataDir 'Rose/worlds.sqlite3'
    if (-not (Test-Path $db)) { throw "The launcher did not create the default saved-worlds database at $db." }

    $logDeadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $logDeadline) {
        $log = Read-LauncherLog
        if ($log -match 'ROSE ' -and $log -match "Open http://localhost:$Port" -and $log -match 'Rose[\\/]worlds\.sqlite3') { break }
        Start-Sleep -Milliseconds 250
    }
    $log = Read-LauncherLog
    if ($log -notmatch 'ROSE ') { throw "The launcher did not print its Rose version.`n$log" }
    if ($log -notmatch "Open http://localhost:$Port") { throw "The launcher did not print the play address.`n$log" }
    if ($log -notmatch 'Rose[\\/]worlds\.sqlite3') { throw "The launcher did not use the default saved-worlds path.`n$log" }
    if ($log -match '(?i)could not start|Cannot open port') { throw "The launcher reported a startup failure.`n$log" }

    $passed = $true
} finally {
    $stopFailed = $false
    if ($null -ne $process -and -not $process.HasExited) {
        & "$env:SystemRoot\System32\taskkill.exe" /PID $process.Id /T /F | Out-Null
        if (-not $process.WaitForExit(10000)) { $stopFailed = $true }
    }
    $env:LOCALAPPDATA = $savedLocalAppData
    $env:BROWSER = $savedBrowser
    Remove-Item -Path $temp -Recurse -Force -ErrorAction SilentlyContinue
    if ($passed -and $stopFailed) { throw 'The smoke host did not stop after taskkill.' }
}
if ($passed) { Write-Host "PASS: Start-Windows.bat started Rose $version at $base, created its default database and served the launcher page." }
