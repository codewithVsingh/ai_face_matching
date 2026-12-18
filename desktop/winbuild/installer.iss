; Inno Setup 6 script for the EventLens desktop program. Built by build_windows.py --installer.
; Per-user install: no administrator rights, nothing outside the user's own folders. Photos and the
; app's saved state (%LOCALAPPDATA%\EventLensDesktop) are never touched by install, update or uninstall.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\EventLens"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{6F0B2C5A-3E1D-4B7B-9C58-0A1B2C3D4E5F}
AppName=EventLens
AppVersion={#AppVersion}
AppPublisher=EventLens
DefaultDirName={autopf}\EventLens
DefaultGroupName=EventLens
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#OutputDir}
OutputBaseFilename=EventLensDesktop-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\EventLens.exe
CloseApplications=yes
RestartApplications=yes
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "startup"; Description: "Start EventLens when I sign in to Windows"; Flags: unchecked
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\EventLens"; Filename: "{app}\EventLens.exe"
Name: "{userdesktop}\EventLens"; Filename: "{app}\EventLens.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "EventLensDesktop"; ValueData: """{app}\EventLens.exe"" --background"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\EventLens.exe"; Description: "Start EventLens"; Flags: nowait postinstall skipifsilent
Filename: "{app}\EventLens.exe"; Parameters: "--background"; Flags: nowait; Check: WizardSilent
