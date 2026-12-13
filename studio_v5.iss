; Windows installer for Motion Studio v5. Build: .\build_v5.ps1 (runs this with Inno Setup's ISCC).
; Installs for the current user only: no administrator prompt.
[Setup]
AppName=Motion Studio
AppVersion=5.0
AppPublisher=SimpleMovementDetection
AppPublisherURL=https://github.com/Kukyos/SimpleMovementDetection
DefaultDirName={localappdata}\Programs\Motion Studio
DefaultGroupName=Motion Studio
PrivilegesRequired=lowest
OutputDir=release
OutputBaseFilename=MotionStudio-v5-setup
SetupIconFile=studio.ico
UninstallDisplayIcon={app}\MotionStudio.exe
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
DisableProgramGroupPage=yes

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\v5\MotionStudio\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Motion Studio"; Filename: "{app}\MotionStudio.exe"
Name: "{userdesktop}\Motion Studio"; Filename: "{app}\MotionStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MotionStudio.exe"; Description: "Start Motion Studio"; Flags: nowait postinstall skipifsilent
