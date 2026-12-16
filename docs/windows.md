# Windows setup and use

## Use the portable executable

When a binary is available on [GitHub Releases](https://github.com/rishabhahuja12/ModSwitcher_MC/releases), download and run ModSwitch-Windows-x64.exe. It bundles Python and needs Edge WebView2 or Microsoft Edge.

Select the Minecraft directory used by TLauncher on first launch. If TLauncher is installed elsewhere, select its executable when prompted. Run the executable with --setup after closing the app to change that selection.

## Run from source

Install Python 3.10 and Microsoft Edge WebView2 or Microsoft Edge. Open PowerShell in the repository folder and run:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Double-click ModSwitcher.bat. The source launcher listens on 127.0.0.1:8765.

The source edition defaults to %APPDATA%\.minecraft. For a custom directory, start it from the same PowerShell session where you set MODSWITCH_MC_ROOT:

    $env:MODSWITCH_MC_ROOT = 'X:\Games\Minecraft\.minecraft'
    .\ModSwitcher.bat

## Use profiles

- **Save current setup** records the active setup as a profile. **Import pack** accepts supported archives and folders. Online imports require access to the pack's file hosts.
- **Switch & open TLauncher** requires Minecraft and TLauncher to be closed, the matching loader to be installed, and TLauncher to have been run once to create its settings. Start Minecraft from TLauncher after it opens.
- **Restore previous setup** appears if a switch was interrupted. Restore the files before launching Minecraft.

## File locations

The portable edition saves its settings under %LOCALAPPDATA%\ModSwitch. It stores profiles, state, and the recovery journal in .modswitch inside the selected Minecraft folder. The source edition stores those files beside the source and must be on the same drive as Minecraft. Use one edition per game folder so they don't keep separate records of the same files.

ModSwitch reads TLauncher.exe from the game folder by default and looks for tlauncher-2.0.properties in a neighboring .tlauncher directory or under %APPDATA%\.tlauncher. For advanced layouts, set MODSWITCH_TLAUNCHER_EXE or MODSWITCH_TLAUNCHER_PROPERTIES. MODSWITCH_DOWNLOADS overrides the Downloads folder.
