"""Cross-build the pinned macOS MAME frame bridge and SDL with Longreach LLVM."""

from pathlib import Path
import argparse
import hashlib
import json
import os
import plistlib
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[3]


def sha(path):
    with Path(path).open("rb") as f:
        digest = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest()


def run(*args, **kwargs):
    subprocess.run(list(map(str, args)), check=True, **kwargs)


def copy_framework(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    for child in source.iterdir():
        target = destination / child.name
        if child.is_symlink():
            link = os.readlink(child)
            if target.is_symlink() and os.readlink(target) == link:
                continue
            if target.exists() or target.is_symlink():
                raise ValueError("Unexpected framework link: " + str(target))
            target.symlink_to(link)
        elif child.is_dir():
            copy_framework(child, target)
        else:
            shutil.copyfile(child, target)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inputs", type=Path, default=Path("/inputs"))
    p.add_argument("--cache", type=Path, default=Path("/build"))
    p.add_argument("--out", type=Path, default=Path("/out"))
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    if not 1 <= a.jobs <= 32:
        p.error("--jobs must be 1..32")
    lock = json.loads((ROOT / "tools/windows/inputs.lock.json").read_text())
    commit = (ROOT / "tools/mame/COMMIT").read_text().strip()
    if not lock["downloads"]["mame"]["url"].endswith("/" + commit):
        raise ValueError("The MAME archive differs from tools/mame/COMMIT")
    a.cache.mkdir(parents=True, exist_ok=True)
    a.out.mkdir(parents=True, exist_ok=True)
    sources = {}
    for component, folder in [("mame", "mame"), ("sdl", "sdl-source")]:
        entry = lock["downloads"][component]
        archive = a.inputs / entry["file"]
        if sha(archive) != entry["sha256"]:
            raise ValueError("Pinned source hash mismatch: " + component)
        target = a.cache / folder
        if not target.exists():
            target.mkdir()
            run("tar", "-xzf", archive, "--strip-components=1", "-C", target)
        sources[component] = entry
    recipe = ROOT / "tools/mame/macos"
    mame = a.cache / "mame"
    frontend = mame / "src/frontend/mame/luaengine.cpp"
    if sha(frontend) == "8c4d1eab1eba906e8093a9702e762089207f39146ea61fda83f8334d0bd7b963":
        run("git", "apply", recipe / "frame-bridge.patch", cwd=mame)
    else:
        run("git", "apply", "--reverse", "--check", recipe / "frame-bridge.patch", cwd=mame)
    for name in ["frame_protocol.hpp", "frame_publisher.hpp"]:
        destination = mame / "src/frontend/mame" / name
        if not destination.exists() or sha(destination) != sha(recipe / name):
            shutil.copyfile(recipe / name, destination)
    prefix = Path("/opt/osxcross-prefix").read_text().strip()
    sdks = sorted(Path("/usr/local/osxcross/SDK").glob("MacOSX*.sdk"))
    if len(sdks) != 1:
        raise ValueError("Choose an SDK image containing one pinned macOS SDK")
    cm = "/opt/cmake-3.27.9-linux-x86_64/bin/cmake"
    sdl_build = a.cache / "sdl-macos-build"
    sdl_install = a.cache / "sdl-macos-install"
    run(
        cm,
        "-S",
        a.cache / "sdl-source",
        "-B",
        sdl_build,
        "-G",
        "Unix Makefiles",
        "-DCMAKE_SYSTEM_NAME=Darwin",
        "-DCMAKE_SYSTEM_PROCESSOR=x86_64",
        "-DCMAKE_C_COMPILER=" + prefix + "clang",
        "-DCMAKE_CXX_COMPILER=" + prefix + "clang++",
        "-DCMAKE_OSX_SYSROOT=" + str(sdks[0]),
        "-DCMAKE_OSX_ARCHITECTURES=x86_64",
        "-DCMAKE_OSX_DEPLOYMENT_TARGET=10.13",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_INSTALL_PREFIX=" + str(sdl_install),
        "-DSDL_SHARED=ON",
        "-DSDL_STATIC=OFF",
        "-DSDL_TEST=OFF",
        "-DSDL_TESTS=OFF",
    )
    run(cm, "--build", sdl_build, "--parallel", a.jobs)
    run(cm, "--install", sdl_build)
    # SDL2's CMake build emits a dylib. Give it a standard versioned framework
    # layout, used by MAME's existing upstream SDL framework configuration.
    frameworks = a.cache / "frameworks-llvm"
    framework = frameworks / "SDL2.framework"
    version = framework / "Versions/A"
    version.mkdir(parents=True, exist_ok=True)
    libraries = [p for p in (sdl_install / "lib").glob("libSDL2*.dylib") if not p.is_symlink()]
    if len(libraries) != 1:
        raise ValueError("Ambiguous SDL dylib")
    shutil.copyfile(libraries[0], version / "SDL2")
    shutil.copytree(sdl_install / "include/SDL2", version / "Headers", dirs_exist_ok=True)
    resources = version / "Resources"
    resources.mkdir(exist_ok=True)
    (resources / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleExecutable": "SDL2",
                "CFBundleIdentifier": "org.libsdl.SDL2",
                "CFBundleName": "SDL2",
                "CFBundlePackageType": "FMWK",
                "CFBundleVersion": "2.32.10",
                "CFBundleShortVersionString": "2.32.10",
                "LSMinimumSystemVersion": "10.13",
            }
        )
    )
    shutil.copyfile(a.cache / "sdl-source/LICENSE.txt", resources / "LICENSE.txt")
    for link, target in [
        (framework / "Versions/Current", "A"),
        (framework / "SDL2", "Versions/Current/SDL2"),
        (framework / "Headers", "Versions/Current/Headers"),
        (framework / "Resources", "Versions/Current/Resources"),
    ]:
        if not link.exists():
            link.symlink_to(target)
    run(prefix + "install_name_tool", "-id", "@rpath/SDL2.framework/Versions/A/SDL2", version / "SDL2")
    tools = a.cache / "host-tools"
    tools.mkdir(exist_ok=True)
    (tools / "sw_vers").write_text("#!/bin/sh\necho 10.13.6\n")
    (tools / "sw_vers").chmod(0o755)
    env = dict(
        os.environ, PATH=str(tools) + ":/opt/llvm-21/bin:" + os.environ["PATH"], MACOSX_DEPLOYMENT_TARGET="10.13"
    )
    # MAME forwards target MAKEPARAMS when bootstrapping GENie. Build this
    # executable for the Linux host first, without any Darwin compiler flags.
    genie = mame / "3rdparty/genie/build/gmake.linux"
    run("make", "-C", genie, "-f", "genie.make", "clean")
    run(
        "make",
        "-C",
        genie,
        "-f",
        "genie.make",
        "-j" + str(a.jobs),
        "CC=/opt/llvm-21/bin/clang",
        "CXX=/opt/llvm-21/bin/clang++",
        "AR=/opt/llvm-21/bin/llvm-ar",
        "LDFLAGS=-fuse-ld=lld",
        "config=release",
    )
    run(
        "make",
        "-j" + str(a.jobs),
        "SUBTARGET=consoles",
        "SOURCES=src/mame/nintendo/nes.cpp,src/mame/nintendo/vsnes.cpp,src/mame/nintendo/snes.cpp,src/mame/sega/mdconsole.cpp",
        "TARGETOS=macosx",
        "CROSS_BUILD=1",
        "PTR64=1",
        "OSD=sdl",
        "USE_QTDEBUG=0",
        "SDL_FRAMEWORK_PATH=" + str(frameworks),
        "CC=clang",
        "CXX=clang++",
        "CLANG_VERSION=21.1.8",
        "OVERRIDE_CC=" + prefix + "clang",
        "OVERRIDE_CXX=" + prefix + "clang++",
        "OVERRIDE_LD=" + prefix + "clang++",
        "OVERRIDE_AR=" + prefix + "ar",
        "MAKEPARAMS=CC=" + prefix + "clang CXX=" + prefix + "clang++ LD=" + prefix + "clang++ AR=" + prefix + "ar",
        "ARCHOPTS=-mmacosx-version-min=10.13",
        "LDOPTS=-Wl,-map," + str(a.out.parent / "mame.map"),
        "NOWERROR=1",
        "REGENIE=1",
        cwd=mame,
        env=env,
    )
    shutil.copyfile(mame / "consoles", a.out / "consoles")
    run(prefix + "install_name_tool", "-rpath", str(frameworks), "@loader_path/../../Frameworks", a.out / "consoles")
    copy_framework(framework, a.out / "SDL2.framework")
    notices = a.out / "licenses"
    notices.mkdir(exist_ok=True)
    shutil.copyfile(a.cache / "sdl-source/LICENSE.txt", notices / "SDL2-LICENSE.txt")
    shutil.copyfile(recipe / "LICENSE", notices / "Retrolarium-frame-bridge-BSD-3-Clause.txt")
    shutil.copyfile(mame / "COPYING", notices / "MAME-COPYING")
    shutil.copytree(mame / "docs/legal", notices / "mame-legal", dirs_exist_ok=True)
    for folder in (mame / "3rdparty").iterdir():
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.is_file() and (
                path.name.lower().startswith(("license", "licence", "copying"))
                or folder.name == "libjpeg"
                and path.name == "README"
            ):
                destination = notices / "mame-legal/3rdparty" / folder.name / path.name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, destination)

    (a.out / "build.json").write_text(
        json.dumps(
            {
                "sources": sources,
                "deployment_target": "10.13",
                "compiler": "LLVM 21.1.8",
                "bridge_files": {p.name: sha(p) for p in recipe.iterdir() if p.is_file()},
                "mame_sha256": sha(a.out / "consoles"),
                "sdl_sha256": sha(version / "SDL2"),
                "target_binaries_executed_during_build": False,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
