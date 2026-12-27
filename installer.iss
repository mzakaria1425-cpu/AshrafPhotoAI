; Optional: Inno Setup script (https://jrsoftware.org/isinfo.php) to make a Setup.exe
; Run build_windows.bat first, then open this file in Inno Setup and press Compile.
[Setup]
AppName=Ashraf Photo AI
AppVersion=1.0.0
AppPublisher=Ashraf Photo AI
DefaultDirName={autopf}\AshrafPhotoAI
DefaultGroupName=Ashraf Photo AI
OutputBaseFilename=AshrafPhotoAI_Setup
SetupIconFile=assets\icon.ico
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\AshrafPhotoAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Ashraf Photo AI"; Filename: "{app}\AshrafPhotoAI.exe"
Name: "{autodesktop}\Ashraf Photo AI"; Filename: "{app}\AshrafPhotoAI.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AshrafPhotoAI.exe"; Description: "{cm:LaunchProgram,Ashraf Photo AI}"; Flags: nowait postinstall skipifsilent
