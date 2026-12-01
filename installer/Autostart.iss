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
    Result := (Target <> '') and (Arguments = '') and
              (CompareText(ExpandFileName(Target), ExpandFileName(ExpectedTarget)) = 0);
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
