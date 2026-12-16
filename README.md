# ModSwitch

ModSwitch is a local Windows app for swapping Minecraft modpack profiles in a shared game directory and opening TLauncher with the selected pack's installed version. It supports individual mod toggles, profile editing, pack imports, and recovery after an interrupted switch.

## Windows executable

When a build is published, download **ModSwitch-Windows-x64.exe** from [GitHub Releases](https://github.com/rishabhahuja12/ModSwitcher_MC/releases). It bundles Python and requires Edge WebView2 or Microsoft Edge, plus your own Minecraft and TLauncher installation.

On first launch, select the Minecraft directory used by TLauncher. If TLauncher is elsewhere, you can select its executable. The app stores your selection under **%LOCALAPPDATA%\ModSwitch** and stores each game folder's profiles, state, and recovery journal under its own **.modswitch** directory. To change the selected directory later, close the app and run the executable with **--setup**. Avoid managing the same Minecraft folder from both the source and portable editions because they store profile state separately.

## Setup from source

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
- For **Switch & open TLauncher**, close TLauncher first. Install the matching loader and run TLauncher once so its properties exist. By default, the combined action expects `TLauncher.exe` inside the game directory and `.tlauncher\tlauncher-2.0.properties` beside the game directory. Advanced layouts can set **MODSWITCH_TLAUNCHER_EXE** and **MODSWITCH_TLAUNCHER_PROPERTIES**. ModSwitch opens the launcher, where you start the game.
- After a switch interruption, use **Restore previous setup** before launching Minecraft. When running from source, profiles and recovery files are stored beside the app. Keep the source and game folders on the same drive because switching renames files in place.

Switching manages mod and configuration files and selected pack assets. Saves are shared through Minecraft's own directory. ModSwitch is independent of Minecraft, Mojang, Microsoft, and TLauncher. This repository contains ModSwitch source only. Install the game, launcher, and packs separately.

## Development

Install the test dependencies, install Chromium for Playwright, then run pytest:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
$env:MODSWITCH_MC_ROOT = Join-Path $PWD '.runtime\test-minecraft'
.\.venv\Scripts\python.exe -m pytest
```

## Building a release

On Windows, install **requirements.txt** and **requirements-build.txt** in a clean virtual environment and run **packaging/build-windows.ps1** from that environment. The executable and dependency notices appear in **dist**.

The **Windows executable** GitHub Actions workflow can run manually to produce a downloadable artifact. Pushing a version tag such as **v0.1.0** also creates a draft GitHub Release after the packaged check passes. Verify the Windows build before making the draft public. The executable is unsigned unless signed separately.

macOS is currently unsupported. A DMG requires a macOS implementation of the desktop and TLauncher integration and a build and verification run on macOS.
