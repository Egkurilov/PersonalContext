"""Exercise the queue in a disposable Edge extension, with a simulated server."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from smoke_extension_edge import EDGE, OPENSSL, prepare_extension


def main() -> None:
    if not EDGE.is_file() or not OPENSSL.is_file():
        raise RuntimeError("Installed Edge and OpenSSL are required")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with tempfile.TemporaryDirectory(prefix="personalcontext-queue-synthetic-") as temporary:
        root = Path(temporary)
        extension, extension_id = prepare_extension(root)
        manifest = extension / "manifest.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["background"] = {"service_worker": "synthetic-worker.js", "type": "module"}
        manifest.write_text(json.dumps(data), encoding="utf-8")
        (extension / "synthetic.html").write_text("<!doctype html><title>Synthetic queue test</title>", encoding="utf-8")
        bundle = subprocess.run(["node", "frontend/node_modules/esbuild/bin/esbuild", "scripts/synthetic_queue_worker.ts",
                                 "--bundle", "--format=esm", "--platform=browser", f"--outfile={extension / 'synthetic-worker.js'}"],
                                capture_output=True, text=True, timeout=30, check=False, creationflags=flags)
        if bundle.returncode:
            raise RuntimeError("Synthetic worker compilation failed: " + bundle.stderr[-500:])
        payload = {"executable": str(EDGE), "extension": str(extension), "profile": str(root / "profile"), "extensionId": extension_id}
        result = subprocess.run(["node", "scripts/synthetic_queue_edge.mjs"], input=json.dumps(payload),
                                capture_output=True, text=True, timeout=100, check=False, creationflags=flags)
        if result.returncode or result.stdout != "Synthetic Edge queue lifecycle passed\n":
            raise RuntimeError("Synthetic queue lifecycle failed: " + result.stderr[-1000:])
        print("Synthetic Edge queue lifecycle passed")


if __name__ == "__main__":
    main()
