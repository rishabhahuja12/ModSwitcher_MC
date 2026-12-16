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

    $version = if ($env:GITHUB_REF_NAME -match '^v?(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)$') { $Matches[1] } else { '0.1.0' }
    $compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if (!$compiler) { throw 'Inno Setup compiler (ISCC.exe) is required to build the installer.' }
    & $compiler.Source "/DAppVersion=$version" 'packaging/ModSwitch-Setup.iss'
    if ($LASTEXITCODE) { throw 'Inno Setup failed.' }
} finally {
    Pop-Location
}
