"""Compile Studio and helpers with the selected Longreach Linux LLVM SDK."""

import hashlib
import json
from pathlib import Path
from msvc import run


def build(arch, jobs, gui=True, version="0.3.0-local", *, longreach_crt=False):
    out = Path("/out/native")
    out.mkdir(exist_ok=True)
    sdk = "i386" if arch == "x86" else "amd64"
    toolchain = (
        "/opt/llvm-runtime-xp/toolchain.cmake"
        if longreach_crt
        else "/longreach/cmake/qt5/toolchain-win-" + sdk + "-llvm.cmake"
    )
    command = [
        "cmake",
        "-S",
        "/source/retrolarium-studio",
        "-B",
        out,
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_TOOLCHAIN_FILE=" + toolchain,
        "-DCMAKE_PREFIX_PATH=/opt/qt5-win-" + sdk + "-llvm",
        "-DBUILD_TESTING=OFF",
        "-DRETROLARIUM_PACKAGE_LINK_MAPS=ON",
        "-DRETROLARIUM_CORE_BUILD_TESTS=OFF",
        "-DRETROLARIUM_BUILD_SETUP=ON",
        "-DRETROLARIUM_SETUP_PRIVATE_CRT=" + ("OFF" if longreach_crt else "ON"),
        "-DRETROLARIUM_STUDIO_BUILD_VERSION=" + version,
        "-DRETROLARIUM_BUILD_GUI_REGRESSION=" + ("ON" if gui else "OFF"),
    ]
    if arch == "x64":
        undef = "-U_WIN32_WINNT -UWINVER " if longreach_crt else ""
        command += ["-DCMAKE_CXX_FLAGS=" + undef + "-D_WIN32_WINNT=0x0601 -DWINVER=0x0601"]
        if longreach_crt:
            command.append("-DCMAKE_EXE_LINKER_FLAGS=-Wl,--major-subsystem-version,6,--minor-subsystem-version,1")
    run(*command)
    names = ["retrolarium-studio", "retrolarium-flicky-level-writer", "retrolarium-ymfm-renderer", "rlcore"]
    names += ["retrolarium-setup"]
    if gui:
        names += ["retrolarium-gui-regression"]
    run("cmake", "--build", out, "--target", *names, "--parallel", jobs)
    artifacts = {}
    for name in names:
        found = sorted(out.rglob(name + ".exe"))
        hashes = {hashlib.sha256(p.read_bytes()).hexdigest() for p in found}
        if len(hashes) != 1:
            raise ValueError("Missing or ambiguous native target " + name)
        artifacts[name] = {"path": str(found[0].relative_to(Path("/out"))), "sha256": hashes.pop()}
    (out / "artifacts.json").write_text(json.dumps(artifacts, indent=2) + "\n")
    return artifacts
