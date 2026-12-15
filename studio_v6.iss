; Windows installer for Motion Studio v6. Build: .\build_v6.ps1 (runs this with Inno Setup's ISCC).
; Installs for the current user only: no administrator prompt. Upgrades v5 in place (same folder
; and AppId as v5's default), removing v5's Qt files.
#define Version "6.0.0"
[Setup]
AppId=Motion Studio
AppName=Motion Studio
AppVersion={#Version}
AppVerName=Motion Studio {#Version}
VersionInfoVersion={#Version}
AppPublisher=SimpleMovementDetection
AppPublisherURL=https://github.com/Kukyos/SimpleMovementDetection
AppSupportURL=https://github.com/Kukyos/SimpleMovementDetection/issues
DefaultDirName={localappdata}\Programs\Motion Studio
DefaultGroupName=Motion Studio
PrivilegesRequired=lowest
OutputDir=release
OutputBaseFilename=MotionStudio-v6-setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\MotionStudio.exe
UninstallDisplayName=Motion Studio
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes

[InstallDelete]
; v5 (PySide6 app) left these; v6 replaces them
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\app"

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\v6\MotionStudio\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Motion Studio"; Filename: "{app}\MotionStudio.exe"
Name: "{userdesktop}\Motion Studio"; Filename: "{app}\MotionStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MotionStudio.exe"; Description: "Start Motion Studio"; Flags: nowait postinstall skipifsilent
