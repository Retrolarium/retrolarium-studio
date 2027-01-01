"""Canonical package targets; Kit host identifiers remain a separate contract."""

import json
from pathlib import Path

TARGETS = json.loads((Path(__file__).with_name("build") / "targets.json").read_text(encoding="utf-8"))


CRT_SOURCE = "scripts/build/qt5-windows-xp/h5/crt-source.json"


def windows_target(arch):
    return next(name for name, profile in TARGETS.items() if profile.get("worker_arch") == arch)


def longreach_notices(source: Path) -> bytes:
    """Render the Windows CRT rows for packages built without the VC100 toolchain."""
    lines = source.read_text(encoding="utf-8").splitlines()
    for prefix, replacement in (
        (
            "| Microsoft VC++ 2010 CRT ",
            "| Longreach CRT (Windows, linked statically) | MIT | `licenses/Longreach-CRT-LICENSE.txt` |",
        ),
        ("| GCC stack-probe entry object ", None),
    ):
        (index,) = [i for i, line in enumerate(lines) if line.startswith(prefix)]
        if replacement is None:
            del lines[index]
        else:
            lines[index] = replacement
    return ("\n".join(lines) + "\n").encode()
