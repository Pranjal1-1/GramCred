; GramCred Windows Installer Script (Inno Setup 6)
; Keeps application binaries strictly separate from user financial data in
; %LOCALAPPDATA%\GramCred across install, upgrade, and uninstall.

; NOTE: Authoritative version source is pyproject.toml ([project].version).
; Keep MyAppVersion/MyAppDisplayVersion synchronized until release automation passes /DMyAppVersion.
#define MyAppName "GramCred"
#define MyAppVersion "0.1.0"
#define MyAppDisplayVersion "0.1.0"
#define MyAppPublisher "GramCred"
#define MyAppExeName "GramCred.exe"
#define MyAppDescription "GramCred Financial Intelligence Desktop"

[Setup]
; Stable AppId ensures upgrades install cleanly in-place without duplicating entries.
AppId={{9F7C8A4B-3D2E-4C1A-9B6F-7E8D2A1C5B0E}}
AppName={#MyAppName}
AppVersion={#MyAppDisplayVersion}
AppVerName={#MyAppName} {#MyAppDisplayVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Per-user install works without Administrator privileges; dialog allows override.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
OutputDir=..\dist\installer
OutputBaseFilename=GramCred-Setup-{#MyAppVersion}-x64
SetupIconFile=assets\gramcred.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}.0
VersionInfoProductTextVersion={#MyAppDisplayVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppDescription} Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Only bundle application binaries produced by PyInstaller; NEVER bundle user data.
Source: "..\dist\GramCred\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "{#MyAppDescription}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; Comment: "{#MyAppDescription}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // CRITICAL: Never delete %LOCALAPPDATA%\GramCred during uninstall.
  if CurUninstallStep = usPostUninstall then
  begin
    if not UninstallSilent then
    begin
      MsgBox(
        'GramCred has been uninstalled.' + #13#10 + #13#10 +
        'Your encrypted financial database, keys, backups, and preferences were NOT deleted.' + #13#10 +
        'They remain preserved at:' + #13#10 +
        ExpandConstant('{localappdata}\GramCred') + #13#10 + #13#10 +
        'If you reinstall or upgrade later, GramCred will automatically detect this data.',
        mbInformation, MB_OK
      );
    end;
  end;
end;
