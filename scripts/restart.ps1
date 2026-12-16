$ErrorActionPreference = 'Stop'
$baseUrl = 'http://127.0.0.1:8765'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
$launcher = Join-Path $projectRoot 'launcher.py'

function Get-ListenerId {
    # Match the local listening socket, excluding established connections.
    $rows = netstat.exe -ano -p tcp
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the ModSwitch port.' }
    foreach ($row in $rows) {
        if ($row -match '^\s*TCP\s+(?:127\.0\.0\.1|0\.0\.0\.0):8765\s+0\.0\.0\.0:0\s+\S+\s+(\d+)\s*$') {
            return [int]$Matches[1]
        }
    }
}

$mutex = [Threading.Mutex]::new($false, 'Local\ModSwitchRestart8765')
$locked = $false
try {
    try { $locked = $mutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { Write-Host 'ModSwitch is already restarting.'; exit 0 }
    if (!(Test-Path -LiteralPath $pythonw -PathType Leaf) -or !(Test-Path -LiteralPath $launcher -PathType Leaf)) {
        throw 'Create .venv and install requirements.txt as described in README.md.'
    }

    $ownerId = Get-ListenerId
    if ($ownerId) {
        $old = Get-Process -Id $ownerId
        $spec = Invoke-RestMethod "$baseUrl/openapi.json" -TimeoutSec 5
        if ($old.ProcessName -notin 'python', 'pythonw' -or $spec.info.title -ne 'MC Mod Switcher') {
            throw 'Another application owns port 8765. Close it before starting ModSwitch.'
        }
        $reported = Invoke-RestMethod "$baseUrl/api/instance" -TimeoutSec 5
        if ($reported.directory -ne $projectRoot) { throw 'Close the other ModSwitch installation first.' }
        $jobs = Invoke-RestMethod "$baseUrl/api/jobs" -TimeoutSec 5
        if ($jobs | Where-Object status -eq 'running') {
            throw 'A modpack is importing. Let it finish, then reopen ModSwitcher.bat.'
        }
        if ((Get-ListenerId) -ne $ownerId -or $old.HasExited) {
            throw 'The server changed during restart. Reopen ModSwitcher.bat.'
        }
        Write-Host "Stopping ModSwitch (PID $ownerId)..."
        if ($old.CloseMainWindow()) {
            if (!$old.WaitForExit(15000)) { throw 'The ModSwitch window is still closing. Try again when it closes.' }
        } else {
            Stop-Process -InputObject $old -ErrorAction Stop
            if (!$old.WaitForExit(10000)) { throw 'The previous ModSwitch server is still running.' }
        }
    }
    if (Get-ListenerId) { throw 'Port 8765 is still occupied.' }
    Write-Host 'Starting the updated ModSwitch...'
    $fresh = Start-Process -FilePath $pythonw -ArgumentList ('"{0}"' -f $launcher) -WorkingDirectory $projectRoot -PassThru
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    do {
        if ($fresh.HasExited) { throw "ModSwitch exited during startup. See $projectRoot\.runtime\launcher.log." }
        if ((Get-ListenerId) -eq $fresh.Id) { exit 0 }
        Start-Sleep -Milliseconds 300
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "The fresh server did not start listening within 20 seconds. See $projectRoot\.runtime\launcher.log."
} catch {
    [Console]::Error.WriteLine("ModSwitch: " + $_.Exception.Message)
    exit 1
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
