; Skrip Inno Setup untuk Profile Launcher
; Kompilasi: & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss

#define AppName "Profile Launcher"
#define AppVersion "1.1.0"
#define AppPublisher "Benny Surahman"
#define AppExe "Launcher.exe"

[Setup]
AppId={{8F3A1C42-6B7D-4E9A-9C05-2D8E7F1B4A63}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\ProfileLauncher
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto

; instalasi per-user: tanpa UAC, bisa dipasang di PC tanpa hak admin
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

OutputDir=installer_output
OutputBaseFilename=ProfileLauncher-{#AppVersion}-Setup
SetupIconFile=launcher.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; aplikasi harus ditutup sebelum berkasnya ditimpa
; 'force' mematikan proses secara paksa. Penutupan halus lewat Restart Manager
; tidak bekerja untuk jendela Qt.Tool frameless milik widget ini.
CloseApplications=force
RestartApplications=no

[Languages]
Name: "id"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
id.TugasTambahan=Tugas tambahan:
id.IkonDesktop=Buat ikon di &Desktop
id.JalanOtomatis=&Jalankan otomatis saat Windows menyala
id.HapusData=Hapus juga profil dan pengaturan?

[Tasks]
Name: "desktopicon"; Description: "{cm:IkonDesktop}"; GroupDescription: "{cm:TugasTambahan}"
Name: "autostart"; Description: "{cm:JalanOtomatis}"; GroupDescription: "{cm:TugasTambahan}"

[Files]
; Launcher.exe dan seluruh isi _internal hasil build PyInstaller onedir.
; profiles.json sengaja TIDAK disertakan — aplikasi membuatnya sendiri,
; sehingga update tidak menimpa data pengguna.
Source: "dist\Launcher\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Launcher\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "Jalankan {#AppName} sekarang"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; cache boleh dibuang tanpa bertanya; profil ditangani di [Code]
Type: files; Name: "{localappdata}\ProfileLauncher\appid_cache.json"

[Code]
function InitializeUninstall(): Boolean;
var
  ResultCode: Integer;
begin
  // Uninstaller tidak selalu berhasil menutup widget sendiri — jendela Qt.Tool
  // frameless tampaknya luput dari Restart Manager, dan instance kedua bisa
  // tertinggal. Matikan paksa dulu supaya berkasnya tidak terkunci.
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Launcher.exe',
       '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(500);
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\ProfileLauncher');
    if FileExists(DataDir + '\profiles.json') then
    begin
      if MsgBox(ExpandConstant('{cm:HapusData}'), mbConfirmation, MB_YESNO) = IDYES then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;