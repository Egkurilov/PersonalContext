"""Bound the complete installer smoke without changing its acceptance checks."""

import subprocess
import sys
import tempfile

from scripts.installer_process import _stop_process


def run_bounded(command: list[str], *, timeout: float) -> None:
    # A file avoids keeping the CI log pipe open through a surviving descendant.
    with tempfile.TemporaryFile() as output:
        try:
            with subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT) as process:
                try:
                    code = process.wait(timeout=timeout)
                except BaseException:
                    _stop_process(process)
                    raise
            if code:
                raise subprocess.CalledProcessError(code, command)
        finally:
            output.flush()
            size = output.tell()
            output.seek(max(0, size - 65536))
            sys.stdout.write(output.read().decode("utf-8", errors="replace"))
            sys.stdout.flush()


if __name__ == "__main__":
    run_bounded([sys.executable, "scripts/smoke_installer.py"], timeout=480)
