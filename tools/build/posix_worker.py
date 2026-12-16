"""Container worker: cross-compile native code, stage and package one POSIX target."""

from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path("/source/retrolarium-studio")
OUT = Path("/out")
CACHE = Path("/build")
LLVM = "/opt/llvm-21/bin/"
NATIVE = ("retrolarium-studio", "retrolarium-flicky-level-writer", "retrolarium-ymfm-renderer", "rlcore")
sys.path.insert(0, str(ROOT / "tools"))
from build_targets import TARGETS  # noqa: E402


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def run(*args, **kwargs):
    print("+", *args, flush=True)
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(source.stat().st_mode & 0o777)


def unpack(archive, directory):
    if not directory.exists():
        directory.mkdir(parents=True)
        run("tar", "-xzf", archive, "--strip-components=1", "-C", directory)


def native(profile, jobs, version):
    cmake = "/opt/cmake-3.27.9-linux-x86_64/bin/cmake" if profile["suffix"] == ".pkg" else "cmake"
    flags = ["-DCMAKE_TOOLCHAIN_FILE=" + profile["toolchain"], "-DCMAKE_PREFIX_PATH=" + profile["qt_prefix"]]
    if profile["suffix"] == ".pkg":
        # Override the deployment target after including the SDK toolchain;
        # preserve all its C/C++ runtime and emulated-TLS initialization flags.
        toolchain = CACHE / "studio-toolchain.cmake"
        toolchain.write_text('include("' + profile["toolchain"] + '")\nset(CMAKE_OSX_DEPLOYMENT_TARGET 10.13)\n')
        flags[0] = "-DCMAKE_TOOLCHAIN_FILE=" + str(toolchain)
    run(
        cmake,
        "-S",
        ROOT,
        "-B",
        OUT / "native",
        "-G",
        "Unix Makefiles",
        *flags,
        "-DCMAKE_BUILD_TYPE=Release",
        "-DBUILD_TESTING=OFF",
        "-DRETROLARIUM_PACKAGE_LINK_MAPS=ON",
        "-DRETROLARIUM_CORE_BUILD_TESTS=OFF",
        "-DRETROLARIUM_BUILD_GUI_REGRESSION=ON",
        "-DRETROLARIUM_STUDIO_BUILD_VERSION=" + version,
    )
    run(cmake, "--build", OUT / "native", "--target", *NATIVE, "retrolarium-gui-regression", "--parallel", jobs)
    result = {}
    for name in NATIVE:
        paths = [p for p in (OUT / "native").rglob(name) if p.is_file() and not p.is_symlink()]
        if not paths or len({sha(p) for p in paths}) != 1:
            raise ValueError("Missing or ambiguous native target: " + name)
        result[name] = paths[0]
    return cmake, result


def assemblers(profile, jobs, cmake):
    # checkout() verifies the full commit and every recursive p2bin submodule.
    sys.path.insert(0, str(ROOT / "tools/windows"))
    from toolchains import checkout
    from sources import asl_source

    root = CACHE / "assemblers"
    root.mkdir(exist_ok=True)
    cc65, cc_sub = checkout("cc65", root)
    p2bin, p2_sub = checkout("p2bin", root)
    if profile["suffix"] == ".pkg":
        prefix = Path("/opt/osxcross-prefix").read_text().strip()
        compiler, linker = prefix + "clang -mmacosx-version-min=10.13", prefix + "clang"
        link_flags = "-mmacosx-version-min=10.13 -Wl,-no_uuid"
        sdk = next(Path("/usr/local/osxcross/SDK").glob("MacOSX*.sdk"))
        toolchain = CACHE / "assembler-toolchain.cmake"
        toolchain.write_text(
            f"set(CMAKE_SYSTEM_NAME Darwin)\nset(CMAKE_SYSTEM_PROCESSOR x86_64)\nset(CMAKE_C_COMPILER {prefix}clang)\nset(CMAKE_CXX_COMPILER {prefix}clang++)\nset(CMAKE_AR {prefix}ar)\nset(CMAKE_RANLIB {prefix}ranlib)\nset(CMAKE_OSX_SYSROOT {sdk})\nset(CMAKE_OSX_DEPLOYMENT_TARGET 10.13)\n"
        )
    else:
        compiler = linker = "/opt/llvm-runtime-lucid/bin/target-cc"
        link_flags = "-no-pie"
        toolchain = Path(profile["toolchain"])
    run(
        "make",
        "-C",
        cc65 / "src",
        "-j" + str(jobs),
        "ca65",
        "ld65",
        "CC=" + compiler,
        "LD=" + linker,
        "AR=" + LLVM + "llvm-ar",
        "LDFLAGS=" + link_flags,
        "BUILD_ID=Git 0fca835",
    )
    flags = ["-G", "Unix Makefiles", "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_TOOLCHAIN_FILE=" + str(toolchain)]
    run(cmake, "-S", p2bin, "-B", root / "p2bin-target", *flags)
    run(cmake, "--build", root / "p2bin-target", "--target", "p2bin", "--parallel", jobs)
    kit = Path("/source/retrolarium-kit")
    record = json.loads((kit / "src/retrolarium_kit/core/toolchains/manifest.json").read_text())["components"]["asl"][
        "corresponding_sources"
    ][profile["host"]]
    archive, record = asl_source(kit, root, OUT / "inputs" / Path(record["package_path"]).name)
    unpack(archive, root / "asl")
    run(
        cmake,
        "-S",
        root / "asl",
        "-B",
        root / "asl-host",
        "-G",
        "Unix Makefiles",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_C_COMPILER=" + LLVM + "clang",
    )
    run(cmake, "--build", root / "asl-host", "--target", "rescomp", "--parallel", jobs)
    run(
        cmake,
        "-S",
        root / "asl",
        "-B",
        root / "asl-target",
        *flags,
        "-DIMPORT_EXECUTABLES=" + str(root / "asl-host/ImportExecutables.cmake"),
    )
    run(cmake, "--build", root / "asl-target", "--target", "asl", "--parallel", jobs)
    files = {"cc65/ca65": cc65 / "bin/ca65", "cc65/ld65": cc65 / "bin/ld65", "p2bin/p2bin": root / "p2bin-target/p2bin"}
    files.update({"asl/" + name: root / "asl-target" / name for name in ("asl", "as.msg", "cmdarg.msg", "ioerrs.msg")})
    return files, archive, record, {"cc65": cc_sub, "p2bin": p2_sub}


def stage_kit(resources, profile, binaries, tools, archive, source, provenance, submodules):
    kit = resources / "kit"
    shutil.copytree(OUT / "kit-stage/src/retrolarium_kit", kit / "retrolarium_kit")
    for name in provenance["sources"]["core"]["tracked_files"]:
        if Path(name).is_relative_to("python/retrolarium_core"):
            copy(Path("/source/retrolarium-core") / name, kit / Path(name).relative_to("python"))
    copy(binaries["rlcore"], kit / "retrolarium_core/_core" / profile["host"] / "rlcore")
    from package_bootstrap import write_kit_entrypoint

    write_kit_entrypoint(kit)
    base = kit / "retrolarium_kit/core/toolchains"
    manifest = json.loads((base / "manifest.json").read_text())
    for component in manifest["components"].values():
        for item in component["hosts"][profile["host"]]["files"]:
            relative = Path(item["package_path"]).relative_to(Path("payloads") / profile["host"])
            payload = tools[relative.as_posix()]
            copy(payload, base / item["package_path"])
            item.update(sha256=sha(payload), size=payload.stat().st_size)
        if "corresponding_sources" in component:
            component["corresponding_sources"] = {profile["host"]: source}
            copy(archive, base / source["package_path"])
    manifest["host_build_environments"] = {
        profile["host"]: {
            "compiler": "LLVM 21.1.8",
            "builder_image": provenance["qt_sdk_image"],
            "recipe": "tools/build/posix_worker.py",
            "submodules": submodules,
        }
    }
    (base / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    sys.path.insert(0, "/source/retrolarium-kit/tools")
    from package_kit import validate_staged_host

    validate_staged_host(base, profile["host"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", choices=["linux-amd64", "macos-amd64"], required=True)
    p.add_argument("--jobs", type=int, required=True)
    a = p.parse_args()
    provenance = json.loads((OUT / "provenance.json").read_text())
    profile = TARGETS[a.target]
    if provenance["target"] != a.target or provenance["qt_sdk_image"] != profile["sdk_image"]:
        raise ValueError("Worker provenance differs from selected target")
    from release_matrix import public_build_qualification, sdk_revision

    if provenance.get("longreach") != {"commit": sdk_revision(a.target, profile["sdk_image"])}:
        raise ValueError("Worker Longreach revision differs from selected target")
    if provenance.get("release_qualified") is True:
        public_build_qualification(
            a.target, profile["sdk_image"], provenance["sources"], provenance["longreach"], provenance.get("build_host")
        )
    os.environ.update(
        PATH=LLVM + ":/usr/local/osxcross/bin:" + os.environ["PATH"],
        SSL_CERT_FILE=str(OUT / "inputs/cacert.pem"),
        GIT_SSL_CAINFO=str(OUT / "inputs/cacert.pem"),
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="safe.directory",
        GIT_CONFIG_VALUE_0="*",
    )
    for record in provenance["inputs"].values():
        if sha(OUT / "inputs" / record["file"]) != record["sha256"]:
            raise ValueError("Input changed: " + record["file"])
    cmake, binaries = native(profile, a.jobs, provenance["version"])
    tools, archive, source, submodules = assemblers(profile, a.jobs, cmake)
    from posix_runtime import mame, python_runtime

    mame_out = mame(a.target, a.jobs, cmake)
    # Keep the many small Python/Kit files on the container filesystem. Windows
    # Docker bind mounts otherwise turn extraction and inventory into long I/O
    # waits. Only inputs, native outputs, logs and final packages cross the bind.
    workspace = CACHE / "package"
    if workspace.exists():
        if not (workspace / ".retrolarium-staging").is_file() or not workspace.resolve().is_relative_to(CACHE):
            raise ValueError("Unowned package staging")
        shutil.rmtree(workspace)
    workspace.mkdir()
    (workspace / ".retrolarium-staging").write_text("Generated POSIX package\n")
    stage = workspace / "payload"
    stage.mkdir()
    if a.target == "macos-amd64":
        app = stage / "Applications/Retrolarium Studio.app"
        executables, resources = app / "Contents/MacOS", app / "Contents/Resources"
    else:
        app = executables = resources = stage / "opt/retrolarium-studio"
    resources.mkdir(parents=True, exist_ok=True)
    for name, file in binaries.items():
        destination = executables / (name if name == "retrolarium-studio" else "tools/" + name)
        copy(file, destination)
        destination.chmod(0o755)
    if a.target == "macos-amd64":
        native_contents = binaries["retrolarium-studio"].parent.parent
        copy(native_contents / "Info.plist", app / "Contents/Info.plist")
        copy(native_contents / "Resources/retrolarium.icns", resources / "retrolarium.icns")
    stage_kit(resources, profile, binaries, tools, archive, source, provenance, submodules)
    shutil.copytree(ROOT / "resources/licenses", resources / "licenses")
    copy(ROOT / "LICENSE", resources / "LICENSE.txt")
    copy(ROOT / "THIRD-PARTY.md", resources / "THIRD-PARTY.txt")
    shutil.copytree(mame_out, resources / "mame", symlinks=True, ignore=shutil.ignore_patterns("SDL2.framework"))
    if a.target == "macos-amd64":
        shutil.copytree(mame_out / "SDL2.framework", app / "Contents/Frameworks/SDL2.framework", symlinks=True)
        (resources / "mame/consoles").rename(resources / "mame/consoles.exe")
        copy(resources / "mame/licenses/MAME-COPYING", resources / "mame/COPYING")
        shutil.copytree(resources / "mame/licenses/mame-legal", resources / "mame/legal")
    python_info = python_runtime(a.target, resources / "python")
    info = dict(
        provenance,
        base_commits={k: v["commit"] for k, v in provenance["sources"].items()},
        source_changes={k: v["status"] for k, v in provenance["sources"].items()},
        compiler="LLVM 21.1.8",
        python=python_info,
        private_roms_included=False,
        gui_reports_included=False,
        qualification_pending=[]
        if provenance["release_qualified"]
        else ["SDK redistribution/relinking review", "public release acceptance"],
    )
    if a.target == "linux-amd64":
        from elf_requirements import inspect, check

        _, info["abi_requirements"], info["abi_providers"] = inspect(app)
        check(info["abi_requirements"], profile["minimum_abi"])
    else:
        from macho_requirements import inspect as inspect_macos

        info["compiler_sdk"] = next(Path("/usr/local/osxcross/SDK").glob("MacOSX*.sdk")).name
        info["mach_o"] = inspect_macos(stage, profile["minimum_os"].split()[1])
    (resources / "BUILD-INFO.json").write_text(json.dumps(info, indent=2) + "\n")
    from package_readme import write_readme

    write_readme(resources, info, a.target)
    from posix_package import package

    delivery = OUT / "delivery"
    delivery.mkdir(exist_ok=True)
    artifact = package(a.target, stage, app, provenance, delivery)
    # Independently inspect the actual produced payload, not just its staging.
    from release_matrix import inspect_package, verify_runtime_contract, verify_notice_files

    inspected = inspect_package(artifact, a.target)
    verify_runtime_contract(inspected)
    verify_notice_files(inspected)
    receipt = {"status": "BUILT", "target": a.target, "files": {artifact.name: sha(artifact)}}
    (OUT / "success.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print("PACKAGE COMPLETE", a.target, sha(artifact), flush=True)


if __name__ == "__main__":
    main()
