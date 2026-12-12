"""Compatibility entrypoint: use make build-win or tools/build/win.py per architecture."""

import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    worker = Path(__file__).with_name("build") / "win.py"
    for arch in ("i386", "amd64"):
        subprocess.run([sys.executable, str(worker), "--arch", arch, *sys.argv[1:]], check=True)
