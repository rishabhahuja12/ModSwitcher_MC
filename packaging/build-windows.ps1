$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    python packaging/collect-notices.py
    if ($LASTEXITCODE) { throw 'Could not collect third-party notices.' }
    $options = @(
        '--noconfirm', '--clean', '--onefile', '--windowed', '--name', 'ModSwitch-Windows-x64',
        '--add-data', 'static:static', '--add-data', 'LICENSE:.',
        '--add-data', 'dist/THIRD-PARTY-NOTICES.txt:.',
        '--collect-submodules', 'uvicorn', '--collect-all', 'webview', 'launcher.py'
    )
    python -m PyInstaller @options
    if ($LASTEXITCODE) { throw 'PyInstaller failed.' }
} finally {
    Pop-Location
}
