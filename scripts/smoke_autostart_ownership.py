"""Exercise the Inno shortcut ownership helper using only temporary files."""

import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import win32api
from win32com.client import Dispatch


def create_shortcut(path: Path, target: Path, arguments: str = "") -> None:
    shortcut = Dispatch("WScript.Shell").CreateShortcut(str(path))
    shortcut.TargetPath = str(target)
    shortcut.Arguments = arguments
    shortcut.Save()


def main() -> None:
    compiler = Path(sys.argv[1]).resolve(strict=True)
    include = (Path(__file__).resolve().parents[1] / "installer/Autostart.iss").resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="pc-autostart-probe-") as temporary:
        root = Path(temporary)
        script = root / "probe.iss"
        script.write_text(f'''[Setup]
AppName=PersonalContext synthetic shortcut probe
AppVersion=1
CreateAppDir=no
Uninstallable=no
PrivilegesRequired=lowest
OutputDir={root}
OutputBaseFilename=probe
[Code]
#include "{include}"
function InitializeSetup: Boolean;
var S: String;
begin
  if RemoveOwnedStartupShortcut(ExpandConstant('{{param:link}}'), ExpandConstant('{{param:target}}')) then S := 'ok'
  else S := 'refused';
  if not SaveStringToFile(ExpandConstant('{{param:result}}'), S, False) then
    RaiseException('Cannot write synthetic result');
  Result := False;
end;
''', encoding="utf-8")
        subprocess.run([str(compiler), "/Qp", str(script)], check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        executable = root / "probe.exe"
        target = root / "app" / "PersonalContext.exe"
        foreign = root / "other" / "PersonalContext.exe"
        link, result = root / "synthetic.lnk", root / "result.txt"

        def invoke(expected: str, expected_target: Path = target) -> None:
            result.unlink(missing_ok=True)
            process = subprocess.run([str(executable), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                                      f"/link={link}", f"/target={expected_target}", f"/result={result}"],
                                     check=False, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
            if process.returncode == 0 or result.read_text(encoding="ascii") != expected:
                raise RuntimeError("Synthetic shortcut probe failed")

        invoke("ok")
        create_shortcut(link, foreign)
        invoke("refused")
        if not link.is_file():
            raise RuntimeError("Foreign shortcut removed")
        create_shortcut(link, target, "--demo")
        invoke("refused")
        if not link.is_file():
            raise RuntimeError("Modified shortcut removed")
        link.write_bytes(b"not a shortcut")
        invoke("refused")
        if not link.is_file():
            raise RuntimeError("Invalid shortcut removed")
        create_shortcut(link, target)
        link.chmod(stat.S_IREAD)
        try:
            invoke("refused")
            if not link.is_file():
                raise RuntimeError("Read-only shortcut removed")
        finally:
            link.chmod(stat.S_IREAD | stat.S_IWRITE)
        target.parent.mkdir()
        target.touch()
        foreign.parent.mkdir()
        foreign.touch()
        short = win32api.GetShortPathName(str(target))
        if os.path.normcase(short) != os.path.normcase(str(target)):
            create_shortcut(link, foreign)
            invoke("refused", Path(short))
            if not link.is_file():
                raise RuntimeError("Foreign shortcut removed for short path")
            create_shortcut(link, target)
            invoke("ok", Path(short))
            if link.exists():
                raise RuntimeError("Matching short-path shortcut not removed")
            create_shortcut(link, target)
        invoke("ok")
        if link.exists():
            raise RuntimeError("Owned shortcut not removed")
    print("Synthetic startup shortcut ownership checks passed")


if __name__ == "__main__":
    main()
