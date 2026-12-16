# Development and releases

Start with the [source setup](windows.md#run-from-source). The backend lives in app/, the browser interface in static/, and the tests in tests/. Packaging inputs and scripts are in packaging/.

## Run checks on Windows

    .\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
    .\.venv\Scripts\python.exe -m playwright install chromium
    $env:MODSWITCH_MC_ROOT = Join-Path $PWD '.runtime\test-minecraft'
    .\.venv\Scripts\python.exe -m pytest

The fixtures use temporary game directories.

## Build locally

In the activated virtual environment:

    python -m pip install -r packaging/requirements.txt
    .\packaging\build-windows.ps1

The unsigned Windows x64 executable and dependency notices appear in dist/.

## Build on GitHub

The [Windows executable workflow](https://github.com/rishabhahuja12/ModSwitcher_MC/actions/workflows/windows-release.yml) can be run manually to produce a downloadable Actions artifact. A run on a v* tag also creates a draft GitHub Release after the packaged check passes. Download and verify the executable on Windows before publishing the draft. The executable is a portable app and does not include a setup wizard.
