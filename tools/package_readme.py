"""One user README contract for all four package producers."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = {
    "win-i386": "Windows x86, XP SP3 or later; current-user setup or portable ZIP",
    "win-amd64": "Windows x64, 7 SP1 or later; current-user setup or portable ZIP",
    "linux-amd64": "Linux x64 DEB; dependencies from the packaged ELF files; system Python >=3.11",
    "macos-amd64": "macOS x64 component PKG; deployment target 10.13, runtime acceptance still required",
}


def write_readme(destination, info, target):
    commits = info["base_commits"]
    fields = {"version": info["version"], "requirements": REQUIREMENTS[target], "sdk_image": info["qt_sdk_image"]}
    for name in ("studio", "core", "kit"):
        fields[name + "_url"] = "https://github.com/Retrolarium/retrolarium-" + name + "/tree/" + commits[name]
        fields[name + "_file_url"] = "https://github.com/Retrolarium/retrolarium-" + name + "/blob/" + commits[name]
    qt = json.loads((ROOT / "resources/licenses/qt-3rdparty/manifest.json").read_text())["source"]
    fields.update(
        qt_source_url=qt["url"],
        qt_source_sha256=qt["sha256"],
        mame_url="https://github.com/mamedev/mame/tree/" + (ROOT / "tools/mame/COMMIT").read_text().strip(),
    )
    fields["python_provider"] = info.get("python", {}).get("provider", "source-built CPython 3.14.6 with YY-Thunks")
    (destination / "README.txt").write_text(
        (ROOT / "packaging/README.txt.in").read_text().format(**fields), encoding="utf-8", newline="\n"
    )
