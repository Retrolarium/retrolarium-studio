"""CPython and its C extensions built on Linux using Clang/LLD."""

import argparse
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from msvc import Compiler, run

B = Path("/build")
INPUTS = Path("/inputs")
P = B / "python"


def unzip(filename, destination):
    if destination.exists():
        return
    destination.mkdir()
    with zipfile.ZipFile(INPUTS / filename) as archive:
        for name in archive.namelist():
            relative = Path(*Path(name).parts[1:])
            if not relative.parts or name.endswith("/"):
                continue
            if ".." in relative.parts:
                raise ValueError(name)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))


def prepare():
    unzip("zlib-ng-2.2.4.zip", B / "zlib")
    for name in ["bzip2-1.0.8", "xz-5.2.5", "mpdecimal-4.0.0", "sqlite-3.50.4.0", "zstd-1.5.7"]:
        unzip(name + ".zip", B / name)
    prepare_core()


def prepare_core():
    marker = P / ".retrolarium-patched"
    if not marker.exists():
        patch = (Path(__file__).resolve().parent / "patches/python-runtime.patch").read_text()
        file = B / "python-compat.patch"
        file.write_text(patch)
        run("patch", "--batch", "--fuzz=0", "-p1", "-i", file, cwd=P)
        marker.touch()
    socket = P / "Modules/socketmodule.c"
    text = socket.read_text()
    new = text.replace("<Rpc.h>", "<rpc.h>")
    if new != text:
        socket.write_text(new)


def zlib(c):
    tools = B / "tools"
    tools.mkdir(exist_ok=True)
    lib = tools / "llvm-lib"
    lib.write_text("""#!/usr/bin/env python3
import subprocess,sys
args=sys.argv[1:];out=next(a[5:] for a in args if a.lower().startswith('/out:'))
objects=[a for a in args if not a.lower().startswith(('/out:','/nologo','/machine:'))]
subprocess.run(['/opt/llvm-21/bin/llvm-ar','rcsD',out,*objects],check=True)
""")
    lib.chmod(0o755)
    flags = " ".join("/imsvc" + str(p) for p in c.includes)
    toolchain = B / "msvc-toolchain.cmake"
    toolchain.write_text(f'''set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_PROCESSOR {"i686" if c.arch == "x86" else "AMD64"})
set(CMAKE_C_COMPILER /opt/llvm-21/bin/clang-cl)
set(CMAKE_C_COMPILER_TARGET {c.target})
set(CMAKE_LINKER /opt/llvm-21/bin/lld-link)
set(CMAKE_AR /build/tools/llvm-lib)
set(CMAKE_RC_COMPILER /opt/llvm-21/bin/llvm-rc)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreaded)
set(CMAKE_C_FLAGS_INIT "{flags}")
''')
    run(
        "cmake",
        "-S",
        B / "zlib",
        "-B",
        B / "zlib-build",
        "-G",
        "Ninja",
        "-DCMAKE_TOOLCHAIN_FILE=" + str(toolchain),
        "-DCMAKE_BUILD_TYPE=Release",
        "-DZLIB_COMPAT=ON",
        "-DBUILD_SHARED_LIBS=OFF",
        "-DZLIB_ENABLE_TESTS=OFF",
        "-DZLIBNG_ENABLE_TESTS=OFF",
        "-DWITH_NATIVE_INSTRUCTIONS=OFF",
        "-DWITH_OPTIM=OFF",
    )
    run("cmake", "--build", B / "zlib-build", "--target", "zlib", "--parallel", c.jobs)
    return B / "zlib-build/zlibstatic.lib"


class PythonBuilder:
    def __init__(self, c):
        self.c = c
        self.out = B / "python-out"
        self.out.mkdir(exist_ok=True)
        self.includes = [
            P / "Include",
            P / "Include/internal",
            P / "Include/internal/mimalloc",
            P / "PC",
            P / "Python",
            P / "Modules/_hacl",
            P / "Modules/_hacl/include",
            B / "python-host/Python",
            B / "zlib",
            B / "zlib-build",
        ]
        self.values = {
            "PySourcePath": str(P) + "/",
            "PyVPath": "",
            "PyDebugExt": "",
            "SysWinVer": "3.14",
            "PyDllName": "python314",
            "GeneratedFrozenModulesDir": str(B / "python-host") + "/",
            "zlibNgDir": str(B / "zlib") + "/",
            "GeneratedZlibNgDir": str(B / "zlib-build") + "/",
            "bz2Dir": str(B / "bzip2-1.0.8") + "/",
            "lzmaDir": str(B / "xz-5.2.5") + "/",
            "mpdecimalDir": str(B / "mpdecimal-4.0.0") + "/",
            "sqlite3Dir": str(B / "sqlite-3.50.4.0") + "/",
            "zstdDir": str(B / "zstd-1.5.7") + "/",
            "OutDir": str(self.out) + "/",
            "GitVersion": "",
            "GitTag": "",
            "GitBranch": "",
        }
        self.common = ['PY3_DLLNAME=L"python3"']

    def expand(self, text):
        def sub(m):
            if m[1] not in self.values:
                raise ValueError("Unknown project property " + m[1])
            return self.values[m[1]]

        return re.sub(r"\$\(([^)]+)\)", sub, text).replace("\\", "/")

    def condition(self, text):
        if not text:
            return True
        text = text.strip()
        if text == "$(IncludeExternals)":
            return True
        text = text.replace("$(Platform)", "Win32" if self.c.arch == "x86" else "x64")
        for prop, value in [
            ("UseJIT", "false"),
            ("UseTIER2", "0"),
            ("UseTailCallInterp", "false"),
            ("DisableRemoteDebug", "false"),
            ("WITH_COMPUTED_GOTOS", ""),
            ("PlatformToolset", "ClangCL"),
            ("Configuration", "Release"),
        ]:
            text = text.replace("$(" + prop + ")", value)
        parts = re.split(r"\s+or\s+", text)

        def test(part):
            terms = re.split(r"\s+and\s+", part)
            results = []
            for term in terms:
                match = re.fullmatch(r"'([^']*)'\s*(==|!=)\s*'([^']*)'", term.strip())
                if not match:
                    raise ValueError("Unsupported condition " + text)
                results.append((match[1] == match[3]) == (match[2] == "=="))
            return all(results)

        return any(test(part) for part in parts)

    def values_for(self, node, kind):
        result = []
        for item in node.findall("{*}" + kind):
            if self.condition(item.get("Condition")):
                value = re.sub(r"%\([^)]+\)", "", item.text or "")
                result += [self.expand(p.strip()) for p in value.split(";") if p.strip()]
        return result

    def compile_project(self, name, extra_defines=(), extra_includes=()):
        root = ET.parse(P / "PCbuild" / (name + ".vcxproj")).getroot()
        includes = list(self.includes) + list(extra_includes)
        defines = list(self.common) + list(extra_defines)
        libs = []
        for group in root.findall("{*}ItemDefinitionGroup"):
            if not self.condition(group.get("Condition")):
                continue
            node = group.find("{*}ClCompile")
            if node is not None:
                includes += [
                    (P / "PCbuild" / v).resolve() for v in self.values_for(node, "AdditionalIncludeDirectories")
                ]
                defines += self.values_for(node, "PreprocessorDefinitions")
            node = group.find("{*}Link")
            if node is not None:
                libs += self.values_for(node, "AdditionalDependencies")
        # Portable C arithmetic replaces the optional MASM mpdecimal backend.
        if name == "_decimal":
            defines = [d for d in defines if d not in ["MASM", "PPRO"]] + ["ANSI"]
        tasks = []
        for group in root.findall("{*}ItemGroup"):
            if not self.condition(group.get("Condition")):
                continue
            for item in group.findall("{*}ClCompile"):
                if not item.get("Include") or not self.condition(item.get("Condition")):
                    continue
                source = (P / "PCbuild" / self.expand(item.get("Include"))).resolve()
                inc = includes + [
                    (P / "PCbuild" / v).resolve() for v in self.values_for(item, "AdditionalIncludeDirectories")
                ]
                defs = defines + self.values_for(item, "PreprocessorDefinitions")
                options = self.values_for(item, "AdditionalOptions")
                tasks.append((source, inc, defs, options))
        return self.c.compile("python-" + name, tasks), libs

    def project(self, name, extra_defines=(), extra_includes=(), extra_libs=(), static=False):
        objs, libs = self.compile_project(name, extra_defines, extra_includes)
        if static:
            return self.c.archive(self.out / (name + ".lib"), objs)
        dll = name not in ["python", "pythonw"]
        filename = {
            "pythoncore": "python314.dll",
            "python": "python.exe",
            "pythonw": "pythonw.exe",
            "python3dll": "python3.dll",
            "sqlite3": "sqlite3.dll",
        }.get(name, name + ".pyd")
        std = ["kernel32.lib", "advapi32.lib", "shell32.lib", "ole32.lib", "oleaut32.lib", "user32.lib"]
        core = [] if name == "pythoncore" else [self.out / "python314.lib"]
        libs = [B / "zlib-build/zlibstatic.lib" if lib == "zlib-ng.lib" else lib for lib in libs]
        return self.c.link(
            self.out / filename,
            objs,
            [B / "yy-link/yy.lib", *core, *extra_libs, *libs, *std],
            dll=dll,
            gui=name == "pythonw",
        )


STANDARD_EXTENSIONS = (
    "_asyncio",
    "_bz2",
    "_decimal",
    "_elementtree",
    "_multiprocessing",
    "_overlapped",
    "_queue",
    "_socket",
    "_uuid",
    "_zoneinfo",
    "_zstd",
    "pyexpat",
    "select",
    "unicodedata",
    "winsound",
)


def main(argv=None):
    args = argparse.ArgumentParser()
    args.add_argument("--arch", default="x86")
    args.add_argument("--jobs", type=int, default=4)
    args.add_argument("--phase", choices=["all", "core"], default="all")
    args = args.parse_args(argv)
    c = Compiler(args.arch, args.jobs)
    prepare()
    lib = zlib(c)
    print("ZLIB ARCHIVE", lib, lib.exists(), flush=True)
    p = PythonBuilder(c)
    p.project(
        "pythoncore", extra_defines=["Py_BUILD_CORE", "Py_BUILD_CORE_BUILTIN", "Py_ENABLE_SHARED"], extra_libs=[lib]
    )
    p.project("python")
    p.project("pythonw")
    p.project("python3dll", extra_defines=['PYTHON_DLL_NAME="python314"'])
    for name in STANDARD_EXTENSIONS:
        p.project(name)
    p.project("liblzma", static=True)
    p.project("_lzma")
    p.project("sqlite3")
    p.project("_sqlite3", extra_libs=[p.out / "sqlite3.lib"])
    print("PYTHON LLVM CORE/STDLIB BUILT", flush=True)
    from ffi import build as build_ffi

    dll, headers = build_ffi(c)
    p.project("_ctypes", extra_includes=[headers], extra_libs=[dll.with_suffix(".lib")])
    if args.phase == "core":
        return
    from openssl import build as build_ssl

    libs, headers = build_ssl(c)
    ssl_libs = [libs["libssl"], libs["libcrypto"], "crypt32.lib", "ws2_32.lib", "gdi32.lib", "user32.lib"]
    for name in ["_ssl", "_hashlib"]:
        p.project(name, extra_includes=headers, extra_libs=ssl_libs)
    print("PYTHON SSL/CTYPES LLVM BUILT", flush=True)


def stage(destination, yy_dll, *, binaries=None):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    modules = destination / "DLLs"
    modules.mkdir(exist_ok=True)
    binaries = B / "python-out" if binaries is None else Path(binaries)
    for path in binaries.iterdir():
        if path.suffix not in [".dll", ".pyd", ".exe"]:
            continue
        target = destination if path.name.startswith("python") else modules
        shutil.copyfile(path, target / path.name)
    shutil.copyfile(yy_dll, destination / Path(yy_dll).name)
    skip = {"test", "tests", "tkinter", "idlelib", "turtledemo", "ensurepip", "site-packages", "__pycache__"}
    shutil.copytree(
        P / "Lib",
        destination / "Lib",
        dirs_exist_ok=True,
        ignore=lambda folder, names: [n for n in names if n in skip or n.endswith(".pyc")],
    )
    shutil.copyfile(P / "LICENSE", destination / "LICENSE.txt")
    shutil.copyfile(INPUTS / "cacert.pem", destination / "cacert.pem")
    (destination / "python314._pth").write_text("Lib\nDLLs\n.\n../kit\nimport site\n")
    shutil.copyfile(Path(__file__).with_name("runtime_site.py"), destination / "sitecustomize.py")
    run(
        B / "python-host/python",
        "-m",
        "compileall",
        "-q",
        "-j",
        "2",
        "--invalidation-mode",
        "checked-hash",
        "-s",
        destination,
        "-p",
        "python",
        destination,
    )
    print("PYTHON RUNTIME STAGED", destination, flush=True)


if __name__ == "__main__":
    main()
