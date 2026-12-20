; Installer for JV Switch Access  (build: ISCC installer.iss)
#define AppVersion "1.0"

[Setup]
AppId={{B2D4F0A7-3C65-4E0B-8F1D-71C9A5E2D346}
AppName=JV Switch Access
AppVersion={#AppVersion}
AppVerName=JV Switch Access {#AppVersion}
AppPublisher=Jonathan
DefaultDirName={localappdata}\Programs\JV Switch Access Free
DefaultGroupName=JV Switch Access
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=dist
OutputBaseFilename=JV-Switch-Access-Setup-{#AppVersion}
SetupIconFile=switch_keyboard.ico
UninstallDisplayIcon={app}\JV Switch Access.exe
LicenseFile=LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "startup"; Description: "Start JV Switch Access when Windows starts"
Name: "desktopicon"; Description: "Put a JV Switch Access icon on the desktop"

[Files]
Source: "dist\JV Switch Access\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD-PARTY.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "switch_keyboard.pyw"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "mouse_icons.py"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "switch_keyboard.ico"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "jv_switch_access.spec"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "installer.iss"; DestDir: "{app}\source"; Flags: ignoreversion
Source: "requirements.txt"; DestDir: "{app}\source"; Flags: ignoreversion

[Icons]
Name: "{group}\JV Switch Access"; Filename: "{app}\JV Switch Access.exe"
Name: "{group}\Uninstall JV Switch Access"; Filename: "{uninstallexe}"
Name: "{userdesktop}\JV Switch Access"; Filename: "{app}\JV Switch Access.exe"; Tasks: desktopicon
Name: "{userstartup}\JV Switch Access"; Filename: "{app}\JV Switch Access.exe"; Tasks: startup

[Run]
Filename: "{app}\JV Switch Access.exe"; Parameters: "--show"; Description: "Start JV Switch Access now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill.exe"; Parameters: "/IM ""JV Switch Access.exe"" /F"; Flags: runhidden; RunOnceId: "CloseKeyboard"
