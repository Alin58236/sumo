; Inno Setup 6 script for Sumo.
; Build:  ISCC /DAppVersion=1.0.0 installer\windows\Sumo.iss   (needs the unpacked build in dist\Sumo)
; Output: dist\Sumo-<version>-Windows-Setup.exe
;
; Installs per user (no admin prompt) to %LOCALAPPDATA%\Programs\Sumo, with a Start menu entry
; and a Desktop shortcut (ticked by default). Montserrat's OFL licence ships inside the build.
;
; This file is ASCII-only on purpose: Inno Setup reads BOM-less scripts as ANSI.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{B5E0D1C8-A2AF-4594-AB14-9012B1D7A93B}
AppName=Sumo
AppVersion={#AppVersion}
AppVerName=Sumo {#AppVersion}
AppPublisher=Alin Stoia
AppPublisherURL=https://github.com/Alin58236/sumo
DefaultDirName={autopf}\Sumo
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
SetupIconFile=..\..\sumo\gui\sumo.ico
UninstallDisplayIcon={app}\Sumo.exe
UninstallDisplayName=Sumo
CloseApplications=yes
OutputDir=..\..\dist
OutputBaseFilename=Sumo-{#AppVersion}-Windows-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\..\dist\Sumo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Sumo"; Filename: "{app}\Sumo.exe"
Name: "{autodesktop}\Sumo"; Filename: "{app}\Sumo.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Sumo.exe"; Description: "Launch Sumo"; Flags: nowait postinstall skipifsilent
