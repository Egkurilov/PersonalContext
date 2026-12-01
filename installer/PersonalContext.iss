#define AppVersion "0.1.0"
#if Ver != 0x06070400
  #error Build requires Inno Setup 6.7.4.
#endif

[Setup]
AppId={{13A96698-E7A8-4BA4-AD40-012D57D437C1}
AppName=PersonalContext
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\PersonalContext
DefaultGroupName=PersonalContext
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=PersonalContext-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\PersonalContext.exe

[Files]
Source: "..\dist\PersonalContext\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs notimestamp

[Tasks]
Name: "autostart"; Description: "Запускать PersonalContext при входе в Windows (сбор активности не включается)"; Flags: unchecked

[Icons]
Name: "{autoprograms}\PersonalContext"; Filename: "{app}\PersonalContext.exe"
Name: "{userstartup}\PersonalContext"; Filename: "{app}\PersonalContext.exe"; Tasks: autostart; Check: CanCreateStartupShortcut; Flags: uninsneveruninstall

[Code]
#include "VersionGuard.iss"
#include "Autostart.iss"

function CanCreateStartupShortcut: Boolean;
var LinkPath: String;
begin
  LinkPath := ExpandConstant('{userstartup}\PersonalContext.lnk');
  Result := not FileExists(LinkPath) or IsOwnedStartupShortcut(LinkPath, ExpandConstant('{app}\PersonalContext.exe'));
end;

procedure WarnStartupUnavailable;
begin
  SuppressibleMsgBox('Не удалось изменить автозапуск. Проверьте ярлык PersonalContext в папке автозагрузки.',
                     mbError, MB_OK, IDOK);
end;

procedure RemoveStartupIfOwned;
begin
  if not RemoveOwnedStartupShortcut(ExpandConstant('{userstartup}\PersonalContext.lnk'),
                                    ExpandConstant('{app}\PersonalContext.exe')) then WarnStartupUnavailable;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then begin
    if not IsTaskSelected('autostart') then RemoveStartupIfOwned
    else if not IsOwnedStartupShortcut(ExpandConstant('{userstartup}\PersonalContext.lnk'),
                                       ExpandConstant('{app}\PersonalContext.exe')) then WarnStartupUnavailable;
  end;
end;

function StopInstalledApp: Boolean;
var
  ResultCode: Integer;
  Executable: String;
begin
  Executable := ExpandConstant('{app}\PersonalContext.exe');
  Result := True;
  if FileExists(Executable) then
    Result := Exec(Executable, '--shutdown', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not InstalledVersionAllowed then
    Result := 'Установлена более новая или неизвестная версия PersonalContext. Установка отменена.'
  else if not StopInstalledApp then
    Result := 'Не удалось остановить PersonalContext. Закройте приложение и повторите установку.';
end;

function InitializeUninstall: Boolean;
begin
  Result := StopInstalledApp;
  if not Result then
    MsgBox('Не удалось остановить PersonalContext. Закройте приложение и повторите удаление.', mbError, MB_OK);
end;
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then begin
    RemoveStartupIfOwned;
    if not UninstallSilent then
      if MsgBox('Удалить локальные данные PersonalContext, включая резервные копии? Выберите «Нет», чтобы сохранить их.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        if not DelTree(ExpandConstant('{localappdata}\PersonalContext'), True, True, True) then
          MsgBox('Не удалось полностью удалить локальные данные. Проверьте каталог PersonalContext в LocalAppData.', mbError, MB_OK);
  end;
end;
