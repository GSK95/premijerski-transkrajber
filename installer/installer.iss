; Premijerski Transkrajber - installer bez admin prava (per-user)
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppName "Premijerski Transkrajber"
#define AppExe "Transkrajber.exe"
#define Upia "{commoncf64}\Adobe\Adobe Desktop Common\RemoteComponents\UPI\UnifiedPluginInstallerAgent\UnifiedPluginInstallerAgent.exe"
#define UninstKey "Software\Microsoft\Windows\CurrentVersion\Uninstall\PremijerskiTranskrajber"

[Setup]
; 1.0.x je koristio AppId {6F3C2A51-...} sa Inno uninstallerom; 1.1+ ima novi (deinstalacija preko exe-a)
AppId={{8B1E5D27-4A9C-4F3B-9D61-2C7E0A4B5F18}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=PremijerskiTranskrajber_Setup_{#AppVersion}
SetupIconFile=..\build\icon.ico
; Deinstalacija ide preko potpisanog Transkrajber.exe --uninstall (vidi [Registry]),
; jer bi Inno-ov unins000.exe bio još jedan nepotpisan exe (Smart App Control ga blokira).
Uninstallable=no
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoCompany={#AppName}
VersionInfoDescription={#AppName} - installer
VersionInfoCopyright=MIT License
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=8
CloseApplications=force
RestartApplications=no
#ifdef SIGN
SignTool=signtool
#endif

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
en.TaskAutostart=Pokreni Transkrajber automatski sa Windowsom (preporučeno)
en.TaskDesktop=Ikonica na desktopu
en.TaskPlugin=Instaliraj Premiere Pro plugin
en.RunApp=Pokreni Transkrajber sada (prvi put skida CUDA ~1.3 GB i model ~3 GB)
en.InstallingPlugin=Instaliram Premiere Pro plugin...

[Tasks]
Name: "autostart"; Description: "{cm:TaskAutostart}"
Name: "plugin"; Description: "{cm:TaskPlugin}"; Check: UpiaExists
Name: "desktopicon"; Description: "{cm:TaskDesktop}"; Flags: unchecked

[Files]
Source: "..\build\dist\Transkrajber\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{userprograms}\{#AppName} - titlovi (folder)"; Filename: "{userdocs}\Premijerski Transkrajber"
Name: "{userprograms}\{#AppName} - deinstaliraj"; Filename: "{app}\{#AppExe}"; Parameters: "--uninstall"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Unos u Settings -> Apps (HKCU, bez admin prava); deinstalacija = Transkrajber.exe --uninstall
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: string; ValueName: "DisplayName"; ValueData: "{#AppName}"
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: string; ValueName: "DisplayVersion"; ValueData: "{#AppVersion}"
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: string; ValueName: "Publisher"; ValueData: "{#AppName}"
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: string; ValueName: "DisplayIcon"; ValueData: "{app}\{#AppExe}"
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: string; ValueName: "InstallLocation"; ValueData: "{app}"
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: string; ValueName: "UninstallString"; ValueData: """{app}\{#AppExe}"" --uninstall"
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: string; ValueName: "QuietUninstallString"; ValueData: """{app}\{#AppExe}"" --uninstall --silent"
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: dword; ValueName: "NoModify"; ValueData: 1
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: dword; ValueName: "NoRepair"; ValueData: 1
Root: HKCU; Subkey: "{#UninstKey}"; ValueType: dword; ValueName: "EstimatedSize"; ValueData: 6000000
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PremijerskiTranskrajber"; ValueData: """{app}\{#AppExe}"""; Tasks: autostart

[Dirs]
Name: "{userdocs}\Premijerski Transkrajber"

[Run]
Filename: "{#Upia}"; Parameters: "/install ""{app}\_internal\plugin\PremijerskiTranskrajber.ccx"""; StatusMsg: "{cm:InstallingPlugin}"; Flags: runhidden waituntilterminated; Tasks: plugin
Filename: "{app}\{#AppExe}"; Description: "{cm:RunApp}"; Flags: nowait postinstall

[Code]
function UpiaExists: Boolean;
begin
  Result := FileExists(ExpandConstant('{#Upia}'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { ugasi tray ako radi (stara verzija) }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssDone then
  begin
    { verzija 1.0.x je imala Inno uninstaller - ukloni njegov unos i fajlove }
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F3C2A51-9B7E-4C1D-8E2A-5D7B3F9A1C42}_is1');
    DeleteFile(ExpandConstant('{app}\unins000.exe'));
    DeleteFile(ExpandConstant('{app}\unins000.dat'));
    { CUDA više nije u paketu (skida se pri prvom pokretanju) - obriši staru kopiju }
    DelTree(ExpandConstant('{app}\_internal\cuda'), True, True, True);
  end;
end;
