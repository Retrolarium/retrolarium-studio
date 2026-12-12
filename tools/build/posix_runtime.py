"""LLVM MAME/SDL builds and the explicitly declared POSIX Python runtimes."""

import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
from posix_worker import ROOT, OUT, CACHE, LLVM, copy, run, unpack, sha


def mame(target, jobs, cmake):
    output = OUT / "mame"
    output.mkdir(exist_ok=True)
    if target == "macos-amd64":
        run(
            "python3",
            ROOT / "tools/mame/macos/build.py",
            "--inputs",
            OUT / "inputs",
            "--cache",
            CACHE / "mame-runtime",
            "--out",
            output,
            "--jobs",
            jobs,
        )
        return output
    source = CACHE / "mame-runtime"
    source.mkdir(exist_ok=True)
    # The Qt SDK exports pkg-config paths rooted in its old glibc sysroot.
    # MAME/SDL deliberately use the declared Debian host ABI, not a mixture of
    # host libc headers and the Qt sysroot's features.h/pkg-config metadata.
    host_env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in (
            "PKG_CONFIG_SYSROOT_DIR",
            "PKG_CONFIG_LIBDIR",
            "PKG_CONFIG_PATH",
            "CPATH",
            "C_INCLUDE_PATH",
            "CPLUS_INCLUDE_PATH",
            "LIBRARY_PATH",
            "CFLAGS",
            "CXXFLAGS",
            "CPPFLAGS",
            "LDFLAGS",
        )
    }
    unpack(OUT / "inputs/mame.tar.gz", source / "mame")
    unpack(OUT / "inputs/sdl.tar.gz", source / "sdl")
    run(
        cmake,
        "-S",
        source / "sdl",
        "-B",
        source / "sdl-build",
        "-G",
        "Ninja",
        "-DCMAKE_C_COMPILER=" + LLVM + "clang",
        "-DCMAKE_CXX_COMPILER=" + LLVM + "clang++",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_INSTALL_PREFIX=" + str(source / "sdl-install"),
        "-DSDL_SHARED=ON",
        "-DSDL_STATIC=OFF",
        "-DSDL_TEST=OFF",
        "-DSDL_TESTS=OFF",
        env=host_env,
    )
    run(cmake, "--build", source / "sdl-build", "--parallel", jobs, env=host_env)
    run(cmake, "--install", source / "sdl-build", env=host_env)
    env = dict(
        host_env,
        PATH=str(source / "sdl-install/bin") + ":" + host_env["PATH"],
        PKG_CONFIG_PATH=str(source / "sdl-install/lib/pkgconfig"),
        CC=LLVM + "clang",
        CXX=LLVM + "clang++",
    )
    run(
        "make",
        "-j" + str(jobs),
        "SUBTARGET=consoles",
        "SOURCES=src/mame/nintendo/nes.cpp,src/mame/nintendo/vsnes.cpp,src/mame/nintendo/snes.cpp,src/mame/sega/mdconsole.cpp",
        "TARGETOS=linux",
        "PTR64=1",
        "OSD=sdl",
        "USE_QTDEBUG=0",
        "CC=clang",
        "CXX=clang++",
        "CLANG_VERSION=21.1.8",
        "OVERRIDE_CC=" + LLVM + "clang",
        "OVERRIDE_CXX=" + LLVM + "clang++",
        "OVERRIDE_LD=" + LLVM + "clang++",
        "OVERRIDE_AR=" + LLVM + "llvm-ar",
        "NOWERROR=1",
        "REGENIE=1",
        "OPTIMIZE=2",
        "SYMBOLS=0",
        "NO_USE_PORTAUDIO=1",
        "NO_USE_PIPEWIRE=1",
        "NO_USE_MIDI=1",
        "USE_TAPTUN=0",
        "USE_PCAP=0",
        cwd=source / "mame",
        env=env,
    )
    copy(source / "mame/consoles", output / "consoles")
    run("patchelf", "--set-rpath", "$ORIGIN/lib", output / "consoles")
    if (
        subprocess.check_output(["patchelf", "--print-rpath", str(output / "consoles")], text=True).strip()
        != "$ORIGIN/lib"
    ):
        raise ValueError("MAME cannot find its bundled SDL runtime")
    (output / "consoles").chmod(0o755)
    for lib in (source / "sdl-install/lib").glob("libSDL2*.so*"):
        if not lib.is_symlink():
            copy(lib, output / "lib" / lib.name)
        else:
            link = output / "lib" / lib.name
            link.parent.mkdir(exist_ok=True)
            if not link.is_symlink():
                link.symlink_to(os.readlink(lib))
    copy(source / "sdl/LICENSE.txt", output / "licenses/SDL2-LICENSE.txt")
    copy(source / "mame/COPYING", output / "COPYING")
    shutil.copytree(source / "mame/docs/legal", output / "legal", dirs_exist_ok=True)
    for folder in (source / "mame/3rdparty").iterdir():
        if folder.is_dir():
            for path in folder.iterdir():
                if path.is_file() and (
                    path.name.lower().startswith(("license", "licence", "copying"))
                    or (folder.name == "libjpeg" and path.name == "README")
                ):
                    copy(path, output / "legal/3rdparty" / folder.name / path.name)
    (output / "build.json").write_text(
        json.dumps(
            {
                "compiler": "LLVM 21.1.8",
                "mame_sha256": sha(output / "consoles"),
                "source_commit": (ROOT / "tools/mame/COMMIT").read_text().strip(),
                "target_binaries_executed_during_build": False,
            },
            indent=2,
        )
        + "\n"
    )
    return output


def remove_mach_signature(path):
    """Remove a now-invalid embedded signature after thinning/relocation.

    This produces an explicitly unsigned x86_64 local candidate, not a signed
    or notarized application. It must still pass acceptance on the target OS.
    """
    data = bytearray(path.read_bytes())
    if data[:4] != b"\xcf\xfa\xed\xfe":
        return
    count, size = struct.unpack_from("<II", data, 16)
    offset, commands, signature = 32, [], None
    for _ in range(count):
        command, length = struct.unpack_from("<II", data, offset)
        if length < 8 or offset + length > 32 + size:
            raise ValueError("Invalid Mach-O load commands")
        if command == 0x1D:
            signature = struct.unpack_from("<II", data, offset + 8)
        else:
            commands.append(data[offset : offset + length])
        offset += length
    if signature is not None:
        updated = b"".join(commands)
        data[32 : 32 + size] = updated + bytes(size - len(updated))
        struct.pack_into("<II", data, 16, len(commands), len(updated))
        # Keep __LINKEDIT size/offsets unchanged; the unreferenced blob is harmless.
        path.write_bytes(data)


def python_runtime(target, destination):
    destination.mkdir()
    if target == "linux-amd64":
        launcher = destination / "python.exe"
        launcher.write_text('#!/bin/sh\nexport PYTHONDONTWRITEBYTECODE=1\nexec /usr/bin/python3 -I "$@"\n')
        launcher.chmod(0o755)
        return {"provider": "system", "minimum_version": "3.11", "tkinter_included": False}
    extracted = CACHE / "python-installer"
    if not extracted.exists():
        extracted.mkdir()
        run("xar", "-xf", OUT / "inputs/python-3.11.9-macos11.pkg", cwd=extracted)
    framework = destination / "Python.framework"
    framework.mkdir()
    # No install scripts run: only the hash-verified Python Framework component
    # is extracted into the private application staging tree.
    with (extracted / "Python_Framework.pkg/Payload").open("rb") as payload:
        unzip = subprocess.Popen(["gzip", "-dc"], stdin=payload, stdout=subprocess.PIPE)
        try:
            run("cpio", "-id", "--quiet", cwd=framework, stdin=unzip.stdout)
        finally:
            unzip.stdout.close()
        if unzip.wait():
            raise ValueError("Python Framework payload decompression failed")
    version = framework / "Versions/3.11"
    # Keep a complete stdlib (including licenses), but no GUI/Tcl, developer
    # artifacts, test suite, bundled pip or other architectures.
    # python.org's bin/python3.11 is a launcher for Resources/Python.app.
    # This small core bundle is required even without Tkinter or any GUI module.
    for folder in ("Headers", "share"):
        path = version / folder
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
    for path in list((version / "lib").iterdir()):
        if path.name not in ("python3.11", "libssl.3.dylib", "libcrypto.3.dylib"):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
    for path in list((version / "lib/python3.11").iterdir()):
        if path.name in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip") or path.name.startswith("config-"):
            if path.is_dir():
                shutil.rmtree(path)
    for path in (version / "lib/python3.11/lib-dynload").glob("*.so"):
        if path.name.startswith(("_tkinter.", "_curses.", "_curses_panel.", "readline.")):
            path.unlink()
    for path in list((version / "bin").iterdir()):
        if path.name != "python3.11":
            path.unlink()
    for path in list(framework.rglob("_CodeSignature")):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
    # Top-level framework links to deliberately omitted Headers/Resources are
    # not shipped; broken links cannot enter a release payload.
    for path in list(framework.rglob("*")):
        if path.is_symlink() and not path.exists():
            path.unlink()
    prefix = Path("/opt/osxcross-prefix").read_text().strip()
    records = []
    original = "/Library/Frameworks/Python.framework/Versions/3.11/"
    for path in sorted(framework.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        magic = path.read_bytes()[:4]
        if magic in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
            thin = path.with_name(path.name + ".thin")
            run(prefix + "lipo", path, "-thin", "x86_64", "-output", thin)
            thin.replace(path)
            magic = path.read_bytes()[:4]
        if magic != b"\xcf\xfa\xed\xfe":
            continue
        deps = subprocess.check_output([prefix + "otool", "-L", str(path)], text=True)
        for line in deps.splitlines()[1:]:
            dep = line.strip().split(" (compatibility", 1)[0]
            if dep.startswith(original):
                linked = version / dep[len(original) :]
                if not linked.is_file():
                    raise ValueError("Python dependency was omitted: " + dep)
                run(
                    prefix + "install_name_tool",
                    "-change",
                    dep,
                    "@loader_path/" + os.path.relpath(linked, path.parent),
                    path,
                )
        if path == version / "Python" or path.suffix == ".dylib":
            run(prefix + "install_name_tool", "-id", "@rpath/" + path.name, path)
        remove_mach_signature(path)
        path.chmod(0o755)
        final = subprocess.check_output([prefix + "otool", "-L", str(path)], text=True)
        if original in final:
            raise ValueError("Python still references an external Framework")
        records.append({"path": path.relative_to(destination).as_posix(), "sha256": sha(path), "dependencies": final})
    cert = version / "etc/openssl/cert.pem"
    copy(OUT / "inputs/cacert.pem", cert)
    copy(OUT / "inputs/certifi-LICENSE.txt", destination / "certifi-LICENSE.txt")
    copy(version / "lib/python3.11/LICENSE.txt", destination / "LICENSE.txt")
    copy(extracted / "Resources/License.rtf", destination / "Installer-LICENSE.rtf")
    launcher = destination / "python.exe"
    launcher.write_text("""#!/bin/sh
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export SSL_CERT_FILE="$base/Python.framework/Versions/3.11/etc/openssl/cert.pem"
export PYTHONDONTWRITEBYTECODE=1
exec "$base/Python.framework/Versions/3.11/bin/python3.11" -I "$@"
""")
    launcher.chmod(0o755)
    info = {
        "provider": "python.org universal2 installer (LLVM prebuilt dependency)",
        "version": "3.11.9",
        "openssl": "3.0.13",
        "architecture": "x86_64",
        "tkinter_included": False,
        "signature": "unsigned",
        "relocations": records,
    }
    (destination / "build.json").write_text(json.dumps(info, indent=2) + "\n")
    return {key: value for key, value in info.items() if key != "relocations"}
