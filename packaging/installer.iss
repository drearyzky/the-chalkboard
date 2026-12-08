; Inno Setup script for The Chalkboard. Built by packaging\build.ps1, which passes /DAppVersion=x.y.z.
; Installs for the current user only (no administrator rights). Uninstalling removes the program,
; never the user's data in %LOCALAPPDATA%\The Chalkboard or the AI key in Windows Credential Manager.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E3F2A91-4B7C-4D2E-9A15-27B0C8F41D63}
AppName=The Chalkboard: FM Companion
AppVersion={#AppVersion}
AppPublisher=The Chalkboard
DefaultDirName={localappdata}\Programs\The Chalkboard
DefaultGroupName=The Chalkboard
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=The-Chalkboard-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\The Chalkboard.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; An upgrade replaces the old runtime completely, so no stale library is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\The Chalkboard\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\The Chalkboard"; Filename: "{app}\The Chalkboard.exe"
Name: "{autodesktop}\The Chalkboard"; Filename: "{app}\The Chalkboard.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\The Chalkboard.exe"; Description: "Open The Chalkboard"; Flags: nowait postinstall skipifsilent
