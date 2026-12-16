# Windows setup and use

## Install ModSwitch

Download `ModSwitch-Setup-x64.exe` from [GitHub Releases](https://github.com/rishabhahuja12/ModSwitcher_MC/releases). The setup wizard first asks for the `.minecraft` folder, then defaults the ModSwitch install folder to the same drive. You can change either path. It also offers an optional TLauncher executable, creates a Start Menu shortcut, offers a desktop shortcut, and registers an uninstaller. It installs per user and does not need administrator access.

The setup saves these choices in your Windows profile and launches ModSwitch when it finishes. The portable `ModSwitch-Windows-x64.exe` is also available; it asks for the `.minecraft` folder on first launch. Both builds bundle Python and need Edge WebView2 or Microsoft Edge.

## Run from source

Install Python 3.10 and Microsoft Edge WebView2 or Microsoft Edge. Open PowerShell in the repository folder and run:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Double-click ModSwitcher.bat. The source launcher listens on 127.0.0.1:8765.

The source edition defaults to %APPDATA%\.minecraft. For a custom directory, start it from the same PowerShell session where you set MODSWITCH_MC_ROOT:

    $env:MODSWITCH_MC_ROOT = 'X:\Games\Minecraft\.minecraft'
    .\ModSwitcher.bat

## Use profiles

- Existing mods appear as **Current Minecraft setup** on first launch. To make that setup switchable, choose **Save current setup** and select the matching installed TLauncher version. **Import pack** accepts supported archives and folders. Online imports require access to the pack's file hosts.
- **Switch & open TLauncher** requires Minecraft and TLauncher to be closed, the matching loader to be installed, and TLauncher to have been run once to create its settings. Start Minecraft from TLauncher after it opens.
- **Restore previous setup** appears if a switch was interrupted. Restore the files before launching Minecraft.

## File locations

The portable edition saves its settings under %LOCALAPPDATA%\ModSwitch. It stores profiles, state, and the recovery journal in .modswitch inside the selected Minecraft folder. The source edition stores those files beside the source and must be on the same drive as Minecraft. Use one edition per game folder so they don't keep separate records of the same files.

ModSwitch reads TLauncher.exe from the game folder by default and looks for tlauncher-2.0.properties in a neighboring .tlauncher directory or under %APPDATA%\.tlauncher. For advanced layouts, set MODSWITCH_TLAUNCHER_EXE or MODSWITCH_TLAUNCHER_PROPERTIES. MODSWITCH_DOWNLOADS overrides the Downloads folder.
