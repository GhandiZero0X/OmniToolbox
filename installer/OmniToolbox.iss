; OmniToolbox Windows Installer Script (Inno Setup 6)
; Compile with:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\OmniToolbox.iss

#define MyAppName "OmniToolbox"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "Muhamad Ghandi Nur Setiawan"
#define MyAppURL "https://github.com/GhandiZero0X/OmniToolbox"
#define MyAppExeName "OmniToolbox.exe"

[Setup]
AppId={{7A9B4C2E-6F10-4D3B-9E8A-5C2F1D0A3B4C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=OmniToolbox-Setup-win64
SetupIconFile=..\build\omnitoolbox.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\OmniToolbox\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch OmniToolbox now"; Flags: nowait postinstall skipifsilent
