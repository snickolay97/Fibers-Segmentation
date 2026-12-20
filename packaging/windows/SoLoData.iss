#ifndef StageDir
#define StageDir "..\stage"
#endif
#ifndef DestinationDir
#define DestinationDir ".."
#endif
#ifndef MinimumWindows
#define MinimumWindows "10.0.17763"
#endif

#ifdef TestChannel
#define ProductGuid "5A402FCE-760D-4D07-BF24-33002AEBD9AC"
#else
#define ProductGuid "9C9DAAA0-6E45-4C9F-B541-D727273960AD"
#endif

[Setup]
AppId={{{#ProductGuid}}
#ifdef TestChannel
VersionInfoDescription=SoLoData Trial {#ProductGuid}
DefaultDirName={localappdata}\SoLoData-Isolated-Test
#else
DefaultDirName={localappdata}\Programs\SoLoData
#endif
AppMutex=SoLoDataDesktopActive
AppName=SoLoData
AppVersion={#PilotVersion}
AppPublisher=SoLoData
DefaultGroupName=SoLoData
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
SetupArchitecture=x64
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion={#MinimumWindows}
UninstallDisplayIcon={app}\SoLoData.exe
SetupIconFile={#StageDir}\app\src\desktop\assets\solodata.ico
OutputDir={#DestinationDir}
OutputBaseFilename={#OutputName}
#ifdef PatchOnly
UpdateUninstallLogAppName=yes
#else
UsePreviousSetupType=yes
#endif
UsePreviousAppDir=yes
DisableDirPage=auto
DisableReadyPage=no
RestartApplications=no
SetupMutex=SoLoDataPilotSetup
VersionInfoVersion={#PilotVersion}.0
ArchiveExtraction=full
#ifdef EnableSigning
SignTool=solodata_release
SignedUninstaller=yes
#endif
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

#ifndef PatchOnly
[Types]
Name: "cpu"; Description: "{cm:SoLoDataCpuOnly}"
Name: "cuda"; Description: "{cm:SoLoDataCpuAndCuda}"
Name: "custom"; Description: "{cm:SoLoDataCustom}"; Flags: iscustom

[Components]
Name: "desktop"; Description: "{cm:SoLoDataDesktop}"; Types: cpu cuda custom; Flags: fixed
Name: "samcuda"; Description: "{cm:SoLoDataCuda}"; Types: cuda

#endif
[CustomMessages]
english.SoLoDataCustom=Custom installation
russian.SoLoDataCustom=Выбор компонентов
english.SoLoDataCpuOnly=SoLoData with SAM on CPU
english.SoLoDataCpuAndCuda=SoLoData with SAM on CPU and NVIDIA CUDA
english.SoLoDataDesktop=SoLoData and SAM CPU support
english.SoLoDataCuda=NVIDIA CUDA for SAM (downloads about 2.0 GB during setup)
russian.SoLoDataCpuOnly=SoLoData с SAM на CPU
russian.SoLoDataCpuAndCuda=SoLoData с SAM на CPU и NVIDIA CUDA
russian.SoLoDataDesktop=SoLoData и обработчик SAM для CPU
russian.SoLoDataCuda=NVIDIA CUDA для SAM (загрузка около 2,0 ГБ при установке)

english.Upgrade=Update
russian.Upgrade=Обновить
english.Repair=Repair
russian.Repair=Восстановить
english.Current=Installed version
russian.Current=Установленная версия
english.Target=Package version
russian.Target=Версия пакета
english.Keep=Project data, preferences and local SAM weights will be kept.
russian.Keep=Проекты, настройки и локальные веса SAM сохранятся.
english.Cpu=SAM on CPU is included. This build uses a separate runtime.
russian.Cpu=Включена поддержка SAM на CPU. Сборка использует отдельную среду.
english.Fetch=Install CUDA 13.0 support. This downloads about 2.0 GB.
russian.Fetch=Установить CUDA 13.0. Будет загружено около 2,0 ГБ.
english.Block=This package cannot replace a newer or unrecognized version of SoLoData.
russian.Block=В этом пакете нельзя заменить более новую или неопознанную версию SoLoData.
english.Occupied=This offline update requires an intact compatible installation. Run the full installer for the target version.
russian.Occupied=Для компактного обновления нужна совместимая исправная среда. Запустите полный установщик целевой версии.
english.WrongDir=Run this update in the original installation folder.
russian.WrongDir=Обновление должно выполняться в исходной папке программы.
english.CloseApp=Save your work and close SoLoData before continuing.
russian.CloseApp=Сохраните работу и закройте SoLoData перед продолжением.
english.Changes=This release checks inherited object classes and protects tile changes if saving fails.
russian.Changes=Эта версия проверяет унаследованные классы объектов и защищает изменения тайлов при ошибке сохранения.
english.Offline=Offline application update. The installed Python and SAM environments are kept.
russian.Offline=Компактное обновление без сети. Установленные среды Python и SAM сохранятся.
english.Preset=New projects without a saved profile use 1024 px tiles with gamma correction off.
russian.Preset=Если нет сохранённого профиля, для новых проектов используются тайлы 1024 px без гамма-коррекции.

english.BackupError=Could not save a temporary copy of the application. Close SoLoData and check free disk space.
russian.BackupError=Не удалось создать временную копию приложения. Закройте SoLoData и проверьте свободное место.
english.VerifyError=The new application files failed validation. Run the full installer.
russian.VerifyError=Файлы новой версии не прошли проверку. Запустите полный установщик.
english.RestoreError=Could not restore all application files. Run the full installer.
russian.RestoreError=Не удалось вернуть все файлы программы. Запустите полный установщик.

#ifndef TestChannel
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

#endif
[Files]
Source: "{#RuntimeManifest}"; Flags: dontcopy
#ifndef PatchOnly
Source: "{#SharedDir}\runtime\*"; DestDir: "{#Bundle}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SharedDir}\app\.sam-common\*"; DestDir: "{#Bundle}\app\.sam-common"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SharedDir}\app\.sam-env\*"; DestDir: "{#Bundle}\app\.sam-env"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SharedDir}\app\.sam-gpu-env\*"; DestDir: "{#Bundle}\app\.sam-gpu-env"; Components: samcuda; Flags: ignoreversion recursesubdirs createallsubdirs
#include CudaFiles
#endif
Source: "{#StageDir}\app\*"; DestDir: "{#Bundle}\app"; Excludes: "__pycache__,*.pyc"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#StageDir}\BUILD-INFO.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\SoLoData.exe"; DestDir: "{app}"; Flags: ignoreversion

#ifndef TestChannel
[Icons]
Name: "{autoprograms}\SoLoData"; Filename: "{app}\SoLoData.exe"; WorkingDir: "{#Bundle}\app"; AppUserModelID: "SoLoData.Desktop"; IconFilename: "{app}\SoLoData.exe"
Name: "{autodesktop}\SoLoData"; Filename: "{app}\SoLoData.exe"; WorkingDir: "{#Bundle}\app"; AppUserModelID: "SoLoData.Desktop"; IconFilename: "{app}\SoLoData.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SoLoData.exe"; WorkingDir: "{#Bundle}\app"; Description: "{cm:LaunchProgram,SoLoData}"; Check: CanLaunch; Flags: nowait postinstall skipifsilent


#endif
[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#ProductGuid}}_is1';
var
  PreviousDir, PreviousVersion, PreviousName, ActionLabel: String;
  Existing, BackedUp, Writing, Failed, InvalidFiles: Boolean;
  Phase: Integer;

procedure PayloadFile(const Name, Expected: String);
var
  Live, Saved: String;
begin
  Live := AddBackslash(WizardDirValue) + Name;
  Saved := ExpandConstant('{tmp}\previous\') + Name;
  case Phase of
    1: if FileExists(Live) then
         if not ForceDirectories(ExtractFileDir(Saved)) or not CopyFile(Live, Saved, False) then Failed := True;
    2: if not FileExists(Live) or (CompareText(GetSHA256OfFile(Live), Expected) <> 0) then begin
         Log('SoLoData: hash failed ' + Name);
         Failed := True;
       end;
    3: if FileExists(Saved) then begin
         if not CopyFile(Saved, Live, False) then Failed := True;
       end else if FileExists(Live) and (CompareText(GetSHA256OfFile(Live), Expected) = 0) then
         if not DeleteFile(Live) then Failed := True;
  end;
end;

procedure ProcessPayload(Mode: Integer);
begin
  Phase := Mode;
  Failed := False;
#include Manifest
end;

function CanLaunch: Boolean;
begin
  Result := not InvalidFiles;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if InvalidFiles then Result := 11;
end;

procedure RestoreApplication;
begin
  if BackedUp and Writing then begin
    ProcessPayload(3);
    if InvalidFiles then begin
      if not RegWriteStringValue(HKCU, UninstallKey, 'DisplayVersion', PreviousVersion) then Failed := True;
      if (PreviousName <> '') and not RegWriteStringValue(HKCU, UninstallKey, 'DisplayName', PreviousName) then Failed := True;
    end;
    if Failed then SuppressibleMsgBox(CustomMessage('RestoreError'), mbError, MB_OK, IDOK)
    else Log('SoLoData: restored previous application files');
  end;
end;

function ValidRuntime: Boolean;
var
  Lines: TArrayOfString;
  I: Integer;
  Path, Root, Expected: String;
  HasCuda: Boolean;
begin
  Result := False;
  Root := AddBackslash(ExpandConstant('{#Bundle}'));
  HasCuda := FileExists(Root + 'app\.sam-gpu-env\python.exe');
  if not LoadStringsFromFile(ExpandConstant('{tmp}\runtime-files.txt'), Lines) then exit;
  if GetArrayLength(Lines) < 100 then exit;
  for I := 0 to GetArrayLength(Lines) - 1 do begin
    Expected := Copy(Lines[I], 1, 64);
    Path := Copy(Lines[I], 66, Length(Lines[I]));
    if HasCuda or (Pos('app\.sam-gpu-env\', Path) <> 1) then begin
      if not FileExists(Root + Path) or (CompareText(GetSHA256OfFile(Root + Path), Expected) <> 0) then begin
        Log('SoLoData: incompatible runtime file ' + Path);
        exit;
      end;
    end;
  end;
  Result := True;
end;

function ValidCuda: Boolean;
var
  P: String;
  Size: Integer;
begin
  P := ExpandConstant('{#Bundle}\app\.sam-gpu-env\Lib\site-packages\');
  Result := False;
#include CudaSizes
  Result := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then Writing := True;
  if CurStep = ssPostInstall then begin
    InvalidFiles := True;
    try
      ProcessPayload(2);
#ifdef PatchOnly
      if FileExists(ExpandConstant('{#Bundle}\app\.sam-gpu-env\python.exe')) and not ValidCuda then Failed := True;
#else
      if not ValidRuntime then Failed := True;
      if WizardIsComponentSelected('samcuda') and not ValidCuda then Failed := True;
#endif
#ifdef FaultTest
      Failed := True;
#endif
      InvalidFiles := Failed;
    except
      Log(GetExceptionMessage);
    end;
    if InvalidFiles then begin
      RestoreApplication;
      SuppressibleMsgBox(CustomMessage('VerifyError'), mbError, MB_OK, IDOK);
    end else Log('SoLoData: verified application SHA256');
    Writing := False;
  end;
end;

procedure DeinitializeSetup;
begin
  if Writing then RestoreApplication;
end;

function InitializeSetup: Boolean;
var
  V, ExeVersion, Target: Int64;
  Ver, Reason: String;
begin
  Result := False;
  Existing := RegKeyExists(HKCU, UninstallKey);
  Reason := '';
#ifdef PatchOnly
  if not Existing then Reason := CustomMessage('Occupied');
#endif
  if Existing then begin
    RegQueryStringValue(HKCU, UninstallKey, 'DisplayName', PreviousName);
    if not RegQueryStringValue(HKCU, UninstallKey, 'InstallLocation', PreviousDir) or
       not RegQueryStringValue(HKCU, UninstallKey, 'DisplayVersion', PreviousVersion) or
       (Length(PreviousDir) < 4) then Reason := CustomMessage('Block');
    PreviousDir := RemoveBackslashUnlessRoot(PreviousDir);
    Ver := PreviousVersion;
    StringChangeEx(Ver, '-pilot', '', True);
    if not StrToVersion(Ver, V) or not StrToVersion('{#PilotVersion}.0', Target) then Reason := CustomMessage('Block')
    else if ComparePackedVersion(V, Target) > 0 then Reason := CustomMessage('Block')
    else if ComparePackedVersion(V, Target) = 0 then ActionLabel := CustomMessage('Repair')
    else ActionLabel := CustomMessage('Upgrade');
#ifdef PatchOnly
    if (Reason = '') and (ComparePackedVersion(V, PackVersionComponents(0,2,1,0)) < 0) then
      Reason := CustomMessage('Occupied');
#endif
    if GetPackedVersion(AddBackslash(PreviousDir) + 'SoLoData.exe', ExeVersion) then
      if ComparePackedVersion(ExeVersion, Target) > 0 then Reason := CustomMessage('Block');
  end;
  if Reason <> '' then begin
    SuppressibleMsgBox(Reason, mbError, MB_OK, IDOK);
    exit;
  end;
  Result := True;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := Existing and ((PageID = wpSelectDir) or (PageID = wpSelectTasks));
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
var
  Info: String;
begin
  Result := '';
  if Existing then Result := CustomMessage('Current') + '   ' + PreviousVersion + NewLine;
  Result := Result + CustomMessage('Target') + '   {#PilotVersion}' + NewLine + NewLine;
#ifdef PatchOnly
  Info := CustomMessage('Offline');
#else
  Info := CustomMessage('Cpu');
  if WizardIsComponentSelected('samcuda') then Info := CustomMessage('Fetch');
#endif
  Result := Result + CustomMessage('Changes') + NewLine + CustomMessage('Preset') + NewLine +
    NewLine + Info + NewLine + CustomMessage('Keep') + NewLine + NewLine + WizardDirValue;
end;

procedure CurPageChanged(PageID: Integer);
begin
  if (PageID = wpFinished) and InvalidFiles then begin
    WizardForm.FinishedHeadingLabel.Caption := 'SoLoData';
    WizardForm.FinishedLabel.Caption := CustomMessage('VerifyError');
    WizardForm.RunList.Visible := False;
  end;
  if Existing and (PageID = wpReady) then begin
    WizardForm.NextButton.Caption := ActionLabel;
    WizardForm.PageNameLabel.Caption := ActionLabel + ' SoLoData';
    WizardForm.PageDescriptionLabel.Caption := PreviousVersion + '  →  {#PilotVersion}';
    WizardForm.ReadyLabel.Caption := CustomMessage('CloseApp');
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Root: String;
  V, Target: Int64;
begin
  Result := '';
  Root := RemoveBackslashUnlessRoot(WizardDirValue);
  if not StrToVersion('{#PilotVersion}.0', Target) then
    Result := CustomMessage('Block')
  else if Existing and (CompareText(Root, PreviousDir) <> 0) then
    Result := CustomMessage('WrongDir')
  else if GetPackedVersion(AddBackslash(Root) + 'SoLoData.exe', V) and
          (ComparePackedVersion(V, Target) > 0) then
    Result := CustomMessage('Block');
  if Result = '' then begin
    try
      if not FileExists(ExpandConstant('{tmp}\runtime-files.txt')) then
        ExtractTemporaryFile('runtime-files.txt');
#ifdef PatchOnly
      if not ValidRuntime or
         (FileExists(ExpandConstant('{#Bundle}\app\.sam-gpu-env\python.exe')) and not ValidCuda) then
        Result := CustomMessage('Occupied');
#endif
    except
      Result := CustomMessage('Occupied');
    end;
  end;
  if (Result = '') and Existing then begin
    ProcessPayload(1);
    if Failed then Result := CustomMessage('BackupError')
    else begin
      BackedUp := True;
      Log('SoLoData: saved previous application files');
    end;
  end;
  if Result <> '' then Log('SoLoData: blocked: ' + Result);
end;
