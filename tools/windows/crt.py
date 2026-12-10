"""Extract the pinned Microsoft redistributable as data, without executing it."""

import json
import shutil
from pathlib import Path
from common import sha256
from msvc import run


def extract(arch):
    b = Path("/build")
    tool = b / "7zip/7zz"
    root = b / ("crt-" + arch)
    if not tool.exists():
        tool.parent.mkdir(exist_ok=True)
        run("tar", "-xJf", "/inputs/7z2501-linux-x64.tar.xz", "-C", tool.parent)
    root.mkdir(exist_ok=True)
    run(tool, "x", Path("/inputs") / ("vcredist_" + arch + ".exe"), "-o" + str(root), "-y", "-bso0")
    updated = root / "updated"
    updated.mkdir(exist_ok=True)
    run(tool, "x", root / "msp_kb2565063.msp", "-o" + str(updated), "-y", "-bso0")
    payload = updated / ("F_CENTRAL_msvcr100_" + arch)
    lock = json.loads(Path("/recipe/inputs.lock.json").read_text())
    if sha256(payload) != lock["architectures"][arch]["crt_sha256"]:
        raise ValueError("CRT payload hash mismatch")
    output = Path("/out/crt")
    output.mkdir(exist_ok=True)
    shutil.copyfile(payload, output / "msvcr100.dll")
    shutil.copyfile(root / "1033/eula.rtf", output / "EULA.rtf")
    return output
