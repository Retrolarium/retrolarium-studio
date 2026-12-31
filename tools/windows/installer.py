"""Build local installer stubs and native makensis with LLVM on Linux."""

import os
import subprocess
import zipfile
from pathlib import Path
from msvc import LLVM, run

B = Path("/build")
INPUTS = Path("/inputs")


def prepare():
    source = B / "nsis"
    if not source.exists():
        source.mkdir()
        run("tar", "-xjf", INPUTS / "nsis-3.13-src.tar.bz2", "--strip-components=1", "-C", source)
    scons = B / "scons"
    if not scons.exists():
        with zipfile.ZipFile(INPUTS / "scons-4.10.1-py3-none-any.whl") as z:
            z.extractall(scons)
    return source, scons


def stub_driver(arch, cpp, load_config, symbol):
    # The SDK drivers add CRT startup and import libraries at link time.
    # The bootstrap is freestanding and has its own entry point.
    cpu, level, major, minor = ("i686", "0x0501", 5, 1) if arch == "x86" else ("x86_64", "0x0601", 6, 1)
    compiler = "clang++" if cpp else "clang"
    return f"""#!/bin/sh
set -eu
link=yes
for arg in "$@"; do
    case "$arg" in
      -c|-E|-S|-M|-MM|-fsyntax-only|--version|-dump*|-print-*) link=no ;;
    esac
done
if [ "$link" = yes ]; then
    set -- "$@" {load_config} -Wl,--undefined={symbol} -nostdlib -static -fuse-ld=lld \\
        -Wl,--no-insert-timestamp,--major-os-version,{major},--minor-os-version,{minor},--major-subsystem-version,{major},--minor-subsystem-version,{minor} \\
        -L/opt/sysroot-xp/lib
fi
exec /opt/llvm-21/bin/{compiler} --no-default-config --target={cpu}-w64-windows-gnu \\
    --sysroot=/opt/sysroot-xp -resource-dir=/opt/llvm-runtime-xp/resource \\
    -isystem /opt/sysroot-xp/include -D_WIN32_WINNT={level} -DWINVER={level} \\
    -ffreestanding -fno-builtin -Qunused-arguments "$@"
"""


def build(arch, jobs, *, longreach_crt=False):
    source, scons = prepare()
    config = source / "SCons/Config/gnu"
    text = config.read_text()
    # PE LLD has no --exclude-libs; the stub already links with -nostdlib.
    updated = text.replace("-nostdlib -Wl,--exclude-libs,msvcrt.a", "-nostdlib")
    if updated != text:
        config.write_text(updated)
    for name in ["memcpy.c", "memset.c"]:
        path = source / "SCons/Config" / name
        text = path.read_text()
        if 'extern "C"' not in text:
            path.write_text('#ifdef __cplusplus\nextern "C" {\n#endif\n' + text + "\n#ifdef __cplusplus\n}\n#endif\n")
    tools = B / "nsis-llvm-setup-tools"
    tools.mkdir(exist_ok=True)
    from runtime import unzip

    unzip("zlib-ng-2.2.4.zip", B / "zlib")
    run(
        "cmake",
        "-S",
        B / "zlib",
        "-B",
        B / "zlib-host",
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_C_COMPILER=" + str(LLVM / "clang"),
        "-DCMAKE_AR=" + str(LLVM / "llvm-ar"),
        "-DCMAKE_RANLIB=" + str(LLVM / "llvm-ranlib"),
        "-DCMAKE_INSTALL_PREFIX=/build/native-deps",
        "-DZLIB_COMPAT=ON",
        "-DBUILD_SHARED_LIBS=OFF",
        "-DZLIB_ENABLE_TESTS=OFF",
        "-DZLIBNG_ENABLE_TESTS=OFF",
    )
    run("cmake", "--build", B / "zlib-host", "--parallel", jobs)
    run("cmake", "--install", B / "zlib-host")
    triple = "i686-w64-mingw32" if arch == "x86" else "x86_64-w64-mingw32"
    # Both the bootstrap and the Qt worker carry the loader policy. Compile
    # its freestanding data with LLVM and add it only when linking target stubs.
    load_config = tools / "load_config.o"
    run(
        Path("/opt/llvm-runtime-xp/bin") / (triple + "-clang++"),
        "-std=c++17",
        "-c",
        "/source/retrolarium-studio/installer/src/load_config.cpp",
        "-o",
        load_config,
    )
    symbol = "__load_config_used" if arch == "x86" else "_load_config_used"
    for name, target in [("gcc", triple + "-clang"), ("g++", triple + "-clang++"), ("windres", triple + "-windres")]:
        path = tools / ("llvm-" + name)
        sdk_tool = Path("/opt/llvm-runtime-xp/bin") / target
        if name == "windres":
            path.write_text("#!/bin/sh\nexec " + str(sdk_tool) + ' "$@"\n')
        elif longreach_crt:
            path.write_text(stub_driver(arch, name == "g++", load_config, symbol))
        else:
            # NSIS provides its own no-CRT entry point; no CRT TLS startup
            # objects or forced dynamic CRT imports belong in its stub.
            text = sdk_tool.read_text()
            for value in ["/opt/sysroot-xp/lib/tls-lld.o", "-lmsvcr100", "-lpsapi"]:
                text = text.replace(value, "")
            text = text.replace(" -static ", " -ffreestanding -fno-builtin -static ")
            insert = (
                'case " $* " in\n'
                '  *" -c "*|*" -E "*|*" -S "*) ;;\n'
                '  *) set -- "$@" ' + str(load_config) + " -Wl,--undefined=" + symbol + " ;;\n"
                "esac\n"
            )
            text = text.replace("exec ", insert + "exec ", 1)
            path.write_text(text)
        path.chmod(0o755)
    for name, target in [("ar", "llvm-ar"), ("ranlib", "llvm-ranlib"), ("as", "clang")]:
        path = tools / ("llvm-" + name)
        if not path.exists():
            path.symlink_to(LLVM / target)
    # The SDK contains only LLVM as the target compiler. Historical gcc/g++
    # spellings are SCons tool discovery names, not executables from GCC.
    env = dict(
        os.environ,
        PATH=str(LLVM) + ":" + os.environ["PATH"],
        PYTHONPATH=str(scons),
        CC="clang",
        CXX="clang++",
        AR="llvm-ar",
        RANLIB="llvm-ranlib",
        LDFLAGS="-fuse-ld=lld",
    )
    args = [
        "python3",
        "-m",
        "SCons",
        "-j" + str(jobs),
        "CC=clang",
        "CXX=clang++",
        "AR=llvm-ar",
        "RANLIB=llvm-ranlib",
        "TARGET_ARCH=" + ("x86" if arch == "x86" else "amd64"),
        "XGCC_W32_PREFIX=" + str(tools / "llvm-"),
        "SKIPTESTS=all",
        "SKIPDOC=all",
        "SKIPMISC=all",
        "SKIPUTILS=all",
        "SKIPPLUGINS=all",
        "NSIS_CONFIG_LOG=yes",
        "PREFIX=/build/nsis-install",
        "NSIS_SCONS_GNU_ENVPATHHACK=1",
        "APPEND_LINKFLAGS=-fuse-ld=lld",
        "APPEND_CPPPATH=/build/native-deps/include",
        "APPEND_LIBPATH=/build/native-deps/lib",
        "install-compiler",
        "install-stubs",
        "install-data",
    ]
    subprocess.run(args, cwd=source, env=env, check=True)
    print("NSIS LLVM BUILT", arch, flush=True)


if __name__ == "__main__":
    import sys

    build(sys.argv[1], 4)
