"""Rebuild the pinned Kit assemblers using the same Linux LLVM SDK."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from common import unpack, sha256
from msvc import LLVM, run

REVISIONS = {"cc65": "0fca83500b1a32fa1758bf2484562a00381f5642", "p2bin": "e26d8aa8c43e285bac5e3b7df3be1adae515994f"}
URLS = {"cc65": "https://github.com/cc65/cc65", "p2bin": "https://github.com/Clownacy/p2bin"}


def checkout(name, root):
    os.environ.setdefault("GIT_SSL_CAINFO", "/inputs/cacert.pem")
    destination = root / name
    fresh = not destination.exists()
    if fresh:
        run("git", "clone", "--no-checkout", URLS[name], destination)
    if (
        fresh
        or subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=destination, text=True).strip() != REVISIONS[name]
    ):
        run("git", "checkout", "--detach", REVISIONS[name], cwd=destination)
    run("git", "submodule", "update", "--init", "--recursive", cwd=destination)
    status = subprocess.check_output(["git", "submodule", "status", "--recursive"], cwd=destination, text=True)
    if any(line.startswith(("-", "+", "U")) for line in status.splitlines()):
        raise ValueError("Unpinned assembler submodule")
    return destination, status


def archived_checkout(name, root):
    """Use only the six source snapshots specified by the offline lock."""
    archives = json.loads(Path(__file__).with_name("assembler-archives.json").read_text())
    if archives[name]["commit"] != REVISIONS[name]:
        raise ValueError(f"{name} archive revision does not match the Windows recipe")
    submodules = []
    for key, record in sorted(archives.items()):
        if key != name and not key.startswith(name + "/"):
            continue
        commit = record["commit"]
        archive = Path("/inputs") / (commit + ".tar")
        if sha256(archive) != record["sha256"]:
            raise ValueError(f"Incorrect source archive for {key}")
        destination = root / key
        destination.mkdir(parents=True, exist_ok=True)
        run("tar", "-xf", archive, "-C", destination)
        if key != name:
            submodules.append(" " + commit + " " + key.removeprefix(name + "/") + "\n")
    return root / name, "".join(submodules)


def build(arch, jobs, *, longreach_crt=False):
    root = Path("/build/assemblers")
    root.mkdir(exist_ok=True)
    out = Path("/out/toolchains")
    out.mkdir(exist_ok=True)
    triple = "i686-w64-mingw32" if arch == "x86" else "x86_64-w64-mingw32"
    tools = Path("/opt/llvm-runtime-xp/bin")
    sources = archived_checkout if longreach_crt else checkout
    source, cc_sub = sources("cc65", root)
    run(
        "make",
        "-C",
        source / "src",
        "-j" + str(jobs),
        "ca65",
        "ld65",
        "CROSS_COMPILE=" + triple + "-",
        "CC=" + str(tools / (triple + "-clang")),
        "AR=" + str(LLVM / "llvm-ar"),
        "USER_CFLAGS=-DENABLE_VIRTUAL_TERMINAL_PROCESSING=0x0004",
        "LDFLAGS=-static -s -Wl,--no-insert-timestamp",
        "BUILD_ID=Git 0fca835",
        # The compact sysroot supplies math via the CRT driver, without libm.
        *(["LDLIBS="] if longreach_crt else []),
    )
    p2bin, p2_sub = sources("p2bin", root)
    profile = Path("/longreach/cmake/qt5") / ("toolchain-win-" + ("i386" if arch == "x86" else "amd64") + "-llvm.cmake")
    if longreach_crt:
        profile = Path("/opt/llvm-runtime-xp/toolchain.cmake")
    flags = [
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        *(["-DRL_TOOL_WIN32_ARGV=ON"] if longreach_crt else []),
        "-DCMAKE_TOOLCHAIN_FILE=" + str(profile),
        "-DCMAKE_EXE_LINKER_FLAGS=-static -s -Wl,--no-insert-timestamp",
    ]
    run(
        "cmake",
        "-S",
        p2bin,
        "-B",
        root / "p2bin-build",
        *flags,
        "-DCMAKE_PROJECT_INCLUDE=" + str(Path(__file__).parent / "compat/tool_paths.cmake"),
        "-DCMAKE_C_FLAGS=-Dinline=__inline",
    )
    run("cmake", "--build", root / "p2bin-build", "--target", "p2bin", "--parallel", jobs)
    kit = Path("/source/retrolarium-kit/src/retrolarium_kit/core/toolchains")
    manifest = json.loads((kit / "manifest.json").read_text())
    import sys

    sys.path.insert(0, "/source/retrolarium-studio/tools/build")
    from sources import asl_source

    original = manifest["components"]["asl"]["corresponding_sources"]["windows-x86_64"]
    # Download is hash-checked on the host as well; do not rely on an ignored
    # ASL archive being materialized inside the Kit checkout.
    archive, asl = asl_source(
        Path("/source/retrolarium-kit"), root, Path("/inputs") / Path(original["package_path"]).name, windows=True
    )
    shutil.copyfile(archive, out / "asl-source.tar.gz")
    asl_root = root / ("asl-" + asl["sha256"][:16])
    asl_root.mkdir(exist_ok=True)
    unpack(archive, asl_root / "source")
    run(
        "cmake",
        "-S",
        asl_root / "source",
        "-B",
        asl_root / "host",
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_C_COMPILER=" + str(LLVM / "clang"),
        "-DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=lld",
    )
    run("cmake", "--build", asl_root / "host", "--target", "rescomp", "--parallel", jobs)
    run(
        "cmake",
        "-S",
        asl_root / "source",
        "-B",
        asl_root / "target",
        *flags,
        "-DCMAKE_PROJECT_INCLUDE=" + str(asl_root / "source/tool_paths.cmake"),
        "-DCMAKE_C_FLAGS=-D__USE_MINGW_ANSI_STDIO=1",
        "-DIMPORT_EXECUTABLES=" + str(asl_root / "host/ImportExecutables.cmake"),
    )
    run("cmake", "--build", asl_root / "target", "--target", "asl", "--parallel", jobs)
    files = {
        "cc65/ca65.exe": source / "bin/ca65.exe",
        "cc65/ld65.exe": source / "bin/ld65.exe",
        "p2bin/p2bin.exe": root / "p2bin-build/p2bin.exe",
        "asl/asl.exe": asl_root / "target/asl.exe",
    }
    files.update({"asl/" + n: asl_root / "target" / n for n in ["as.msg", "cmdarg.msg", "ioerrs.msg"]})
    for rel, path in files.items():
        dest = out / rel
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, dest)
    receipt = {
        "source_commits": REVISIONS,
        "submodules": {"cc65": cc_sub, "p2bin": p2_sub},
        "asl_source": asl,
        "compiler": "LLVM 21.1.8",
        "files": {rel: sha256(p) for rel, p in files.items()},
    }
    (out / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt
