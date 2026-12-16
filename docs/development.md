# Development and releases

Start with the [source setup](windows.md#run-from-source). The backend lives in app/, the browser interface in static/, and the tests in tests/. Packaging inputs and scripts are in packaging/.

## Run checks on Windows

    .\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
    .\.venv\Scripts\python.exe -m playwright install chromium
    $env:MODSWITCH_MC_ROOT = Join-Path $PWD '.runtime\test-minecraft'
    .\.venv\Scripts\python.exe -m pytest

The fixtures use temporary game directories.

## Build locally

In the activated virtual environment, with Inno Setup 6 installed and `ISCC.exe` on PATH:

    python -m pip install -r packaging/requirements.txt
    .\packaging\build-windows.ps1

The Windows setup wizard, portable executable, and dependency notices appear in `dist/`.

## Build on GitHub

The [Windows executable workflow](https://github.com/rishabhahuja12/ModSwitcher_MC/actions/workflows/windows-release.yml) can be run manually to produce downloadable Actions artifacts. Pushing a `v*` tag builds both the setup wizard and portable executable, then publishes a GitHub Release after the packaged check passes.
