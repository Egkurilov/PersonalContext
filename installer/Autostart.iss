function SameStartupTarget(const Target, ExpectedTarget: String): Boolean;
var Actual, Expected: String;
begin
  Result := False;
  if (Target = '') or (ExpectedTarget = '') then exit;
  Actual := ExpandFileName(Target);
  Expected := ExpandFileName(ExpectedTarget);
  if CompareText(Actual, Expected) = 0 then begin Result := True; exit; end;
  if FileExists(Actual) and FileExists(Expected) then
    Result := CompareText(GetShortName(Actual), GetShortName(Expected)) = 0;
end;

function IsOwnedStartupShortcut(const LinkPath, ExpectedTarget: String): Boolean;
var
  Shell, Shortcut: Variant;
  Target, Arguments: String;
begin
  Result := False;
  if not FileExists(LinkPath) then exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Shortcut := Shell.CreateShortcut(LinkPath);
    Target := Shortcut.TargetPath;
    Arguments := Shortcut.Arguments;
    Result := (Arguments = '') and SameStartupTarget(Target, ExpectedTarget);
  except
    Log('Unable to verify startup shortcut.');
  end;
end;

function RemoveOwnedStartupShortcut(const LinkPath, ExpectedTarget: String): Boolean;
begin
  if not FileExists(LinkPath) then Result := True
  else if IsOwnedStartupShortcut(LinkPath, ExpectedTarget) then Result := DeleteFile(LinkPath)
  else Result := False;
end;
