"""Link the bundled interpreter's extension set against the Longreach SDK."""

from pathlib import Path

from check_yy_abi import read_exports
from common import sha256
from longreach_link import Linker, run, yy_contract
from longreach_python import CoreCompiler, apply_patch
from runtime import B, PythonBuilder, STANDARD_EXTENSIONS, unzip

RECIPE = Path(__file__).resolve().parent


def validate(name, imports, exports, yy_exports):
    if not set(imports.get("retrolarium_yy.dll", ())) <= yy_exports:
        raise ValueError(f"{name}: unknown YY import")
    if name == "sqlite3":
        if "sqlite3_open_v2" not in exports:
            raise ValueError("Missing SQLite entry point")
        return
    if "PyInit_" + name not in exports or "python314.dll" not in imports:
        raise ValueError(f"Missing CPython entry point or import in {name}")
    if name == "_sqlite3" and "sqlite3.dll" not in imports:
        raise ValueError("Missing SQLite import")


class ExtensionCompiler(CoreCompiler):
    def flags(self, label, name):
        flags = []
        if label in {"python-_overlapped", "python-_socket", "python-winsound", "python-_ssl"}:
            flags += ["-U_WIN32_WINNT", "-UWINVER", "-D_WIN32_WINNT=0x0A00", "-DWINVER=0x0A00"]
        if label == "python-winsound":
            flags += ["-DSND_SENTRY=0x80000", "-DSND_SYSTEM=0x200000"]
        if label == "python-_decimal":
            flags += ["-include", "mpdecimal64vc.h" if self.arch == "x64" else "mpdecimal32vc.h"]
        if label == "python-_zstd":
            flags.append("-DZSTD_DISABLE_ASM")
        return flags


def build(arch, jobs, directory, root, verified_input, check_executable):
    for key in ("bzip2", "xz", "mpdecimal", "sqlite", "zstd"):
        source = verified_input(key)
        unzip(source.name, B / source.stem)
    patch = apply_patch("extensions")
    # Keep the older XP sysroot. Only Hyper-V's missing socket declarations
    # are supplied by the newer headers, and only for _socket.
    headers = B / "socket-headers"
    headers.mkdir(exist_ok=True)
    run(
        "tar",
        "-xjf",
        verified_input("mingw13"),
        "--strip-components=3",
        "-C",
        headers,
        "mingw-w64-v13.0.0/mingw-w64-headers/include/hvsocket.h",
    )
    linker = Linker(arch, B / "dll-startup")
    ipv6 = headers / "ipv6.o"
    run("target-cc", "-c", linker.root / "libsrc/ws2_32.c", "-o", ipv6)
    ffi = root / "ffi" / (linker.cpu + "-w64-mingw32")
    ssl = root / "openssl"
    ssl_libs = [ssl / "libssl.a", ssl / "libcrypto.a", "-lcrypt32"]
    libraries = {
        "_ssl": ssl_libs,
        "_hashlib": ssl_libs,
        "_socket": [ipv6],
        "_overlapped": [ipv6],
        "_ctypes": [ffi / ".libs/libffi.a", "-lole32", "-loleaut32"],
        "_sqlite3": [directory / "sqlite3.lib"],
    }
    includes = {
        "_socket": [headers],
        "_ctypes": [ffi / "include"],
        "_ssl": [ssl / "include"],
        "_hashlib": [ssl / "include"],
    }
    compiler = ExtensionCompiler(arch, jobs)
    builder = PythonBuilder(compiler)
    _, contract = yy_contract(arch)
    files = {}
    for name in (*STANDARD_EXTENSIONS, "liblzma", "_lzma", "sqlite3", "_sqlite3", "_ctypes", "_ssl", "_hashlib"):
        print("Building", name, flush=True)
        defines = ["FFI_STATIC_BUILD"] if name == "_ctypes" else []
        objects, libs = builder.compile_project(name, defines, includes.get(name, []))
        if name == "liblzma":
            run("llvm-ar", "rcsD", directory / "liblzma.lib", *objects)
            continue
        if name == "_ctypes":
            objects += compiler.compile("ffi-call", [(RECIPE / "compat/rl_ffi_call.c", includes[name], defines, [])])
        deps = [] if name == "sqlite3" else [directory / "python314.lib"]
        deps.extend(libraries.get(name, []))
        for dep in libs:
            deps.append(
                directory / "liblzma.lib"
                if Path(dep).name == "liblzma.lib"
                else "-l" + dep.lower().removesuffix(".lib")
            )
        output = directory / (name + (".dll" if name == "sqlite3" else ".pyd"))
        linker.link(output, objects, deps, import_library=directory / "sqlite3.lib" if name == "sqlite3" else None)
        entry = check_executable(output, arch)
        validate(name, entry["imports"], set(read_exports(output).names), contract)
        files[output.name] = entry
    return {"files": files, "patch_sha256": sha256(patch), "yy_implementation_verified": False}
