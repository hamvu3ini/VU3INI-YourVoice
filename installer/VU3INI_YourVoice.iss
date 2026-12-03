; VU3INI YourVoice — Inno Setup 6.3+ script.
; Compiled by build_release.bat:
;   ISCC.exe /DMyAppVersion=1.0.0 /DPayloadDir=C:\VU3INI_build\payload /DOutputDir=...\dist VU3INI_YourVoice.iss
; The wizard shows its own progress bar and file names; nothing opens a console window.

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef PayloadDir
  #define PayloadDir "..\build\payload"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

#define MyAppName "VU3INI YourVoice"
#define MyAppPublisher "Sasanka Boruah - VU3INI"
#define MyAppContact "hamvu3ini@gmail.com"
#define MyAppExe "runtime\pythonw.exe"
#define MyAppArgs "-m app"
#define MyAppUserModelID "VU3INI.YourVoice"

[Setup]
AppId={{C6685ECF-1432-4F2B-B392-B306E2FFD6C9}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppContact={#MyAppContact}
AppSupportURL=mailto:{#MyAppContact}
AppCopyright=Copyright (C) 2026 Sasanka Boruah - VU3INI. Includes VoiceStudio (AGPL-3.0).
VersionInfoVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} Setup
; Per-user install: no administrator prompt, and the bundled model cache stays writable.
PrivilegesRequired=lowest
DefaultDirName={autopf}\VU3INI YourVoice
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=no
AllowNoIcons=yes
LicenseFile=TERMS.txt
InfoBeforeFile=BEFORE_INSTALL.txt
WizardStyle=modern
WizardSizePercent=110
WizardImageFile=wizard_large.bmp,wizard_large_200.bmp
WizardSmallImageFile=wizard_small.bmp,wizard_small_200.bmp
WizardImageStretch=no
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\assets\app.ico
UninstallDisplayName={#MyAppName}
OutputDir={#OutputDir}
OutputBaseFilename=VU3INI_YourVoice_Setup_v{#MyAppVersion}
; The payload is several GB: span it over 2 GB data slices next to the .exe.
DiskSpanning=yes
; Under 2 GiB: fits GitHub release assets (2 GiB per file) and FAT32 USB sticks (4 GiB).
DiskSliceSize=2000000000
Compression=lzma2/normal
SolidCompression=no
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
ShowLanguageDialog=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel2=This will install [name/ver] on your computer.%n%nEverything it needs — the Python runtime, PyTorch with NVIDIA CUDA and CPU support, FFmpeg, the VoiceStudio engine and its default voice models — is included, so no internet connection is needed.%n%nBy Sasanka Boruah - VU3INI

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Parameters: "{#MyAppArgs}"; WorkingDir: "{app}"; IconFilename: "{app}\assets\app.ico"; AppUserModelID: "{#MyAppUserModelID}"; Comment: "AI voice studio on your computer"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"; IconFilename: "{app}\assets\app.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Parameters: "{#MyAppArgs}"; WorkingDir: "{app}"; IconFilename: "{app}\assets\app.ico"; AppUserModelID: "{#MyAppUserModelID}"; Tasks: desktopicon

[Run]
; Pre-compile the app and engine sources so the first start is faster (hidden, shows a status line).
Filename: "{app}\runtime\python.exe"; Parameters: "-I -m compileall -q -j 0 ""{app}\app"" ""{app}\voicestudio\backend"" ""{app}\voicestudio\omnivoice"""; WorkingDir: "{app}"; StatusMsg: "Preparing the voice engine for its first start..."; Flags: runhidden waituntilterminated
Filename: "{app}\{#MyAppExe}"; Parameters: "{#MyAppArgs}"; WorkingDir: "{app}"; Description: "Start {#MyAppName} now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Byte-code caches and logs created after installation.
Type: filesandordirs; Name: "{app}\app\__pycache__"
Type: filesandordirs; Name: "{app}\models\hub\.locks"
Type: dirifempty; Name: "{app}"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir, SettingsDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\VU3INI_YourVoice');
    SettingsDir := ExpandConstant('{userappdata}\VU3INI_YourVoice');
    if (DirExists(DataDir) or DirExists(SettingsDir)) and (not UninstallSilent) then
      if MsgBox('Also delete your voices, projects, outputs cache and settings?' + #13#10 + #13#10 +
                'Choose No to keep them for a later reinstall.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(DataDir, True, True, True);
        DelTree(SettingsDir, True, True, True);
      end;
    DelTree(ExpandConstant('{app}'), True, True, True);
  end;
end;
