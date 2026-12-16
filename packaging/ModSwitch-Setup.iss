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
WizardImageFile=
WizardSmallImageFile=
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
Source: "..\dist\ModSwitch-Windows-x64.exe"; DestDir: "{tmp}"; Flags: dontcopy
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\ModSwitch"; Filename: "{app}\ModSwitch-Windows-x64.exe"
Name: "{autodesktop}\ModSwitch"; Filename: "{app}\ModSwitch-Windows-x64.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ModSwitch-Windows-x64.exe"; Description: "Launch ModSwitch"; Flags: nowait postinstall skipifsilent

[Code]
var
  MinecraftPage: TInputDirWizardPage;
  TLauncherPage: TInputFileWizardPage;
  InstallFolderInitialized: Boolean;
  SuggestedLauncher: String;

procedure BrowseMinecraftFolderClick(Sender: TObject); forward;
procedure BrowseTLauncherClick(Sender: TObject); forward;

procedure InitializeWizard;
begin
  MinecraftPage := CreateInputDirPage(wpLicense,
    'Minecraft folder',
    'Choose the Minecraft folder used by TLauncher.',
    'Select the .minecraft folder. ModSwitch will store profiles here and default its own installation to the same drive.',
    False, '');
  MinecraftPage.Add('Minecraft folder:');
  MinecraftPage.Values[0] := '';
  MinecraftPage.Buttons[0].OnClick := @BrowseMinecraftFolderClick;

  TLauncherPage := CreateInputFilePage(MinecraftPage.ID,
    'TLauncher location',
    'Choose TLauncher.exe',
    'This is optional when TLauncher.exe is inside the selected Minecraft folder.');
  TLauncherPage.Add('TLauncher.exe (optional):',
    'TLauncher executable (*.exe)|*.exe|All files (*.*)|*.*', '');
  TLauncherPage.Buttons[0].OnClick := @BrowseTLauncherClick;
end;

function BrowsePath(const Mode, StartFolder: String): String;
var
  OutputFile, HelperExe, Params: String;
  ExitCode: Integer;
  Lines: TArrayOfString;
begin
  Result := '';
  OutputFile := ExpandConstant('{tmp}\ModSwitch-SelectedPath.txt');
  DeleteFile(OutputFile);
  HelperExe := ExpandConstant('{tmp}\ModSwitch-Windows-x64.exe');
  if not FileExists(HelperExe) then
    ExtractTemporaryFile('ModSwitch-Windows-x64.exe');
  Params := Mode + ' "' + OutputFile + '"';
  if (StartFolder <> '') and DirExists(StartFolder) then
    Params := Params + ' "' + AddBackslash(StartFolder) + '."';
  if not Exec(HelperExe, Params, ExpandConstant('{tmp}'), SW_SHOWNORMAL,
              ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then begin
    MsgBox('Windows could not open or confirm this selection. You can paste the full path into Setup.', mbError, MB_OK);
    Exit;
  end;
  if LoadStringsFromFile(OutputFile, Lines) and (GetArrayLength(Lines) > 0) then
    Result := Trim(Lines[0]);
  DeleteFile(OutputFile);
end;

procedure BrowseMinecraftFolderClick(Sender: TObject);
var
  Selected: String;
begin
  Selected := BrowsePath('--pick-folder-output', '');
  if Selected <> '' then
    MinecraftPage.Values[0] := Selected;
end;

procedure BrowseTLauncherClick(Sender: TObject);
var
  Selected: String;
begin
  Selected := BrowsePath('--pick-launcher-output', Trim(MinecraftPage.Values[0]));
  if Selected <> '' then
    TLauncherPage.Values[0] := Selected;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = MinecraftPage.ID then begin
    if (Trim(MinecraftPage.Values[0]) = '') or not DirExists(Trim(MinecraftPage.Values[0])) then begin
      MsgBox('Choose an existing .minecraft folder to continue.', mbError, MB_OK);
      Result := False;
    end else if (Trim(TLauncherPage.Values[0]) = '') or
                (Trim(TLauncherPage.Values[0]) = SuggestedLauncher) then begin
      SuggestedLauncher := AddBackslash(Trim(MinecraftPage.Values[0])) + 'TLauncher.exe';
      if not FileExists(SuggestedLauncher) then
        SuggestedLauncher := '';
      TLauncherPage.Values[0] := SuggestedLauncher;
    end;
  end;
  if CurPageID = TLauncherPage.ID then begin
    if (Trim(TLauncherPage.Values[0]) <> '') and
       (not FileExists(Trim(TLauncherPage.Values[0])) or
        (Lowercase(ExtractFileExt(Trim(TLauncherPage.Values[0]))) <> '.exe')) then begin
      MsgBox('Choose an existing TLauncher .exe file, or leave this field blank.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Drive: String;
begin
  if (CurPageID = wpSelectDir) and not InstallFolderInitialized then begin
    Drive := ExtractFileDrive(Trim(MinecraftPage.Values[0]));
    if Drive <> '' then
      WizardForm.DirEdit.Text := Drive + '\ModSwitch';
    InstallFolderInitialized := True;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  SettingsFolder, RootFile, LauncherFile: String;
  Lines: TArrayOfString;
begin
  Result := '';
  SettingsFolder := ExpandConstant('{localappdata}\ModSwitch');
  if not ForceDirectories(SettingsFolder) then begin
    Result := 'ModSwitch could not save the selected folders in your Windows profile.';
    Exit;
  end;

  RootFile := AddBackslash(SettingsFolder) + 'minecraft-root.txt';
  SetArrayLength(Lines, 1);
  Lines[0] := Trim(MinecraftPage.Values[0]);
  if not SaveStringsToUTF8File(RootFile, Lines, False) then begin
    Result := 'ModSwitch could not save the selected Minecraft folder.';
    Exit;
  end;

  LauncherFile := AddBackslash(SettingsFolder) + 'tlauncher-exe.txt';
  if Trim(TLauncherPage.Values[0]) <> '' then begin
    Lines[0] := Trim(TLauncherPage.Values[0]);
    if not SaveStringsToUTF8File(LauncherFile, Lines, False) then begin
      Result := 'ModSwitch could not save the TLauncher location.';
      Exit;
    end;
  end else if FileExists(LauncherFile) then
    DeleteFile(LauncherFile);
end;

