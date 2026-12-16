#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{4D5784AB-4677-4C2F-AB15-8C360EE3B872}
AppName=ModSwitch
AppVersion={#AppVersion}
AppPublisher=Rishabh Ahuja
AppPublisherURL=https://github.com/rishabhahuja12/ModSwitcher_MC
AppSupportURL=https://github.com/rishabhahuja12/ModSwitcher_MC/issues
AppUpdatesURL=https://github.com/rishabhahuja12/ModSwitcher_MC/releases
DefaultDirName={localappdata}\Programs\ModSwitch
DefaultGroupName=ModSwitch
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\dist
OutputBaseFilename=ModSwitch-Setup-x64
WizardStyle=modern
LicenseFile=..\LICENSE
UninstallDisplayIcon={app}\ModSwitch-Windows-x64.exe
Uninstallable=yes
SetupLogging=yes
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\ModSwitch-Windows-x64.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\ModSwitch"; Filename: "{app}\ModSwitch-Windows-x64.exe"
Name: "{autodesktop}\ModSwitch"; Filename: "{app}\ModSwitch-Windows-x64.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ModSwitch-Windows-x64.exe"; Description: "Launch ModSwitch"; Flags: nowait postinstall skipifsilent

