# ModSwitch

ModSwitch is a local Windows app for swapping Minecraft modpack profiles in a shared game directory and opening TLauncher with the selected pack's installed version. It supports individual mod toggles, profile editing, pack imports, and recovery after an interrupted switch.

## Setup

1. Install Python 3.10 and Microsoft Edge WebView2 (or Microsoft Edge).
2. Open PowerShell in this folder and run:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Double-click `ModSwitcher.bat`. The app listens locally on `127.0.0.1:8765`.

The default Minecraft directory is `%APPDATA%\.minecraft`. For a custom location, set `MODSWITCH_MC_ROOT` to the full game directory before starting the app. Set `MODSWITCH_DOWNLOADS` to override the default Downloads folder. For example:

```powershell
$env:MODSWITCH_MC_ROOT = 'X:\Games\Minecraft\.minecraft'
.\ModSwitcher.bat
```

## Using profiles

- Close Minecraft before switching or toggling mods. Back up existing modded worlds before opening them with a different pack.
- Use **Save current setup** to register a setup already in the game directory, or **Import pack** to import a supported ZIP, Modrinth pack, or local folder. Remote imports require network access and supported file hosts.
- For **Switch & open TLauncher**, close TLauncher first. Install the matching loader and run TLauncher once so its properties exist. The combined action expects `TLauncher.exe` inside the game directory and `.tlauncher\tlauncher-2.0.properties` beside the game directory. ModSwitch opens the launcher; you start the game there.
- After a switch interruption, use **Restore previous setup** before launching Minecraft. Profiles and recovery files are stored beside the app. Keep the app and game folders on the same drive because switching renames files in place.

Switching manages mod and configuration files and selected pack assets. Saves are shared through Minecraft's own directory. ModSwitch is independent of Minecraft, Mojang, Microsoft, and TLauncher. This repository contains ModSwitch source only. Install the game, launcher, and packs separately.

## Development

Install the test dependencies, install Chromium for Playwright, then run pytest:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
$env:MODSWITCH_MC_ROOT = Join-Path $PWD '.runtime\test-minecraft'
.\.venv\Scripts\python.exe -m pytest
```
