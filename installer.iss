; Installer for JV Switch Access  (build: ISCC installer.iss)
#define AppVersion "1.2"
#define AppGuid "{B2D4F0A7-3C65-4E0B-8F1D-71C9A5E2D346}"

[Setup]
AppId={{#AppGuid}
AppName=JV Switch Access
AppVersion={#AppVersion}
AppVerName=JV Switch Access {#AppVersion}
AppPublisher=Jonathan
DefaultDirName={autopf}\JV Switch Access Free
DefaultGroupName=JV Switch Access
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
; Setup first asks: also work in administrator programs? "Yes" installs as administrator.
PrivilegesRequiredOverridesAllowed=commandline dialog
UsePreviousPrivileges=no
UsedUserAreasWarning=no
ArchitecturesInstallIn64BitMode=x64compatible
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

[Messages]
PrivilegesRequiredOverrideTitle=JV Switch Access
PrivilegesRequiredOverrideInstruction=Should it also work in programs that run as administrator?
PrivilegesRequiredOverrideText1=If you choose Yes, Windows asks for permission once, now. Your Windows account needs to be an administrator. If you're not sure, choose No.
PrivilegesRequiredOverrideText2=If you choose Yes, Windows asks for permission once, now. Your Windows account needs to be an administrator. If you're not sure, choose No.
PrivilegesRequiredOverrideAllUsers=&Yes, administrator programs too
PrivilegesRequiredOverrideAllUsersRecommended=&Yes, administrator programs too
PrivilegesRequiredOverrideCurrentUser=&No, regular programs only
PrivilegesRequiredOverrideCurrentUserRecommended=&No, regular programs only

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
Name: "{autodesktop}\JV Switch Access"; Filename: "{app}\JV Switch Access.exe"; Tasks: desktopicon
Name: "{userstartup}\JV Switch Access"; Filename: "{app}\JV Switch Access.exe"; Tasks: startup; Check: not IsAdminInstallMode

[Run]
Filename: "{app}\JV Switch Access.exe"; Parameters: "--show"; Description: "Start JV Switch Access now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/delete /tn ""JV Switch Access"" /f"; Flags: runhidden; RunOnceId: "RemoveTask"; Check: IsAdminInstallMode
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""JV Switch Access.exe"" /F"; Flags: runhidden; RunOnceId: "CloseKeyboard"

[UninstallDelete]
Type: files; Name: "{app}\run-as-administrator.txt"

[Code]
const
  UninstKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#AppGuid}_is1';

function InitializeSetup(): Boolean;
begin
  Result := True;
  if not IsAdminInstallMode and RegKeyExists(HKLM, UninstKey) then
  begin
    SuppressibleMsgBox('JV Switch Access is already set up to work in administrator programs.' + #13#10#13#10 +
      'To update it, run this again and choose Yes. To change it to regular programs only, remove it ' +
      'first in Windows Settings, under Apps.', mbInformation, MB_OK, IDOK);
    Result := False;
  end;
end;

// As administrator it must stay in Program Files, where other programs can't change it.
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = wpSelectDir) and IsAdminInstallMode;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Old: String;
  Code: Integer;
begin
  Result := '';
  if IsAdminInstallMode then
  begin
    // take out a regular copy, so there aren't two (run as the ordinary user, not administrator)
    if RegQueryStringValue(HKCU, UninstKey, 'UninstallString', Old) then
      ExecAsOriginalUser(RemoveQuotes(Old), '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE,
        ewWaitUntilTerminated, Code);
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM "JV Switch Access.exe" /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
end;

// Text for the task file. Accented letters are written as numbers, so the file is plain text.
function Esc(S: String): String;
var
  I: Integer;
begin
  StringChangeEx(S, '&', '&amp;', True);
  StringChangeEx(S, '<', '&lt;', True);
  StringChangeEx(S, '>', '&gt;', True);
  Result := '';
  for I := 1 to Length(S) do
    if Ord(S[I]) > 126 then
      Result := Result + '&#' + IntToStr(Ord(S[I])) + ';'
    else
      Result := Result + S[I];
end;

// The task that starts the keyboard as administrator, at sign-in if that was picked.
function MakeTask(): Boolean;
var
  User, Trigger, Xml, Path: String;
  Code: Integer;
begin
  User := Esc(GetEnv('USERDOMAIN') + '\' + GetUserNameString());
  Trigger := '';
  if WizardIsTaskSelected('startup') then
    Trigger := '<LogonTrigger><Enabled>true</Enabled><UserId>' + User + '</UserId></LogonTrigger>';
  Xml := '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">' +
    '<RegistrationInfo><Description>Starts JV Switch Access as administrator.</Description></RegistrationInfo>' +
    '<Triggers>' + Trigger + '</Triggers>' +
    '<Principals><Principal id="Author"><UserId>' + User + '</UserId><LogonType>InteractiveToken</LogonType>' +
    '<RunLevel>HighestAvailable</RunLevel></Principal></Principals>' +
    '<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>' +
    '<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>' +
    '<ExecutionTimeLimit>PT0S</ExecutionTimeLimit><Priority>4</Priority></Settings>' +
    '<Actions Context="Author"><Exec><Command>' + Esc(ExpandConstant('"{app}\JV Switch Access.exe"')) + '</Command>' +
    '<WorkingDirectory>' + Esc(ExpandConstant('{app}')) + '</WorkingDirectory></Exec></Actions></Task>';
  Path := ExpandConstant('{tmp}\task.xml');
  Result := SaveStringToFile(Path, Xml, False) and
    Exec(ExpandConstant('{sys}\schtasks.exe'), '/create /tn "JV Switch Access" /xml "' + Path + '" /f', '', SW_HIDE,
      ewWaitUntilTerminated, Code) and (Code = 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and IsAdminInstallMode then
    if MakeTask() then
      SaveStringToFile(ExpandConstant('{app}\run-as-administrator.txt'),
        'This tells JV Switch Access to start as administrator.', False)
    else
      SuppressibleMsgBox('Setup could not turn on working in administrator programs. The keyboard will still ' +
        'work in regular programs, but it won''t start with Windows by itself.', mbError, MB_OK, IDOK);
end;
