"""Compile the pinned Windows CPython core with the compact Qt 5 CRT SDK."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess

from common import sha256
from runtime import B, P, PythonBuilder, prepare_core


# These translation units reference post-XP APIs. Their declarations are
# needed for compilation. At link time the YY import library must come first.
NEW_API_USERS = {
    "_winapi.c",
    "fileutils.c",
    "posixmodule.c",
    "msvcrtmodule.c",
    "getpath.c",
    "timemodule.c",
    "ceval.c",
}
SIMD = {"/arch:AVX": "-mavx", "/arch:AVX2": "-mavx2"}


def seh_header(destination):
    # Old MinGW headers provide inline definitions for intrinsics that Clang
    # already implements when MS extensions are enabled for __try/__except.
    path = Path("/opt/sysroot-xp/include/psdk_inc/intrin-impl.h")
    names = sorted(set(re.findall(r"^#if __INTRINSIC_PROLOG\((\w+)\)", path.read_text(), re.M)))
    if "_InterlockedAnd" not in names:
        raise ValueError("Unexpected MinGW intrinsics header")
    output = destination / "seh.h"
    output.write_text(
        "".join(f"#if __has_builtin({n})\n#define __INTRINSIC_DEFINED_{n} 1\n#endif\n" for n in names)
        + """#define __INTRINSIC_DEFINED__xgetbv 1
void __stosb(unsigned char *, unsigned char, __SIZE_TYPE__);
"""
    )
    return output


class CoreCompiler:
    def __init__(self, arch, jobs):
        self.arch = arch
        self.jobs = jobs

    def flags(self, label, name):
        # The system msvcrt on XP prints "zd" literally and truncates
        # long long. Use MinGW's C99 formatters for the C API conversions.
        if name in {"unicodeobject.c", "bytesobject.c", "mysnprintf.c"}:
            return ["-D__USE_MINGW_ANSI_STDIO=1"]
        return []

    def compile(self, label, tasks):
        folder = B / "objects" / label
        folder.mkdir(parents=True, exist_ok=True)
        seh = seh_header(folder)

        def compile_one(task):
            source, includes, defines, options = task
            name = source.name
            obj = folder / (
                (source.relative_to(B).as_posix().replace("/", "_") if source.is_relative_to(B) else name) + ".obj"
            )
            command = [
                "target-cc",
                "-O2",
                "-DNDEBUG",
                "-DWIN32",
                # pycore_condvar.h otherwise selects different GIL layouts
                # in units that need newer API declarations for YY-Thunks.
                # Use CPython's XP semaphore implementation throughout.
                "-D_PY_EMULATED_WIN_CV=1",
                "-std=c11",
                "-DENABLE_VIRTUAL_TERMINAL_PROCESSING=4",
                "-DERROR_CONTROL_C_EXIT=572L",
                "-DFILE_DEVICE_CONSOLE=0x50",
            ]
            if name in {"blake2module.c", "hmacmodule.c"} and self.arch == "x64":
                # Clang cpuid.h supplies __cpuidex. Avoid a second external
                # definition from the old MinGW intrinsics in both modules.
                command.append("-D__INTRINSIC_DEFINED___cpuidex=1")
            if name in NEW_API_USERS:
                command += ["-U_WIN32_WINNT", "-UWINVER", "-D_WIN32_WINNT=0x0A00", "-DWINVER=0x0A00"]
            if name == "posixmodule.c":
                command += ["-include", "process.h"]
            if name.startswith("Hacl"):
                command += ["-include", "malloc.h"]
            command += self.flags(label, name)
            needs_seh = name in {"mmapmodule.c", "rl_ffi_call.c"}
            if needs_seh:
                command += [
                    "-include",
                    seh,
                    "-fms-extensions",
                    "-fexceptions",
                    "-fasync-exceptions",
                    "-fseh-exceptions",
                ]
            # Pull intrinsics in before HACL defines __cpuid and mimalloc uses _mm_pause.
            command += ["-include", "intrin.h"]
            command += ["-I" + str(i) for i in includes]
            command += ["-D" + d for d in defines]
            command += [SIMD[opt] for opt in options]
            if self.arch == "x86" and needs_seh:
                # Clang 21's GNU i686 backend leaves the SEH table labels
                # undefined. Preserve GNU headers and frontend ABI in IR.
                # Only the LLVM COFF code generator needs the MS SEH target.
                ir = obj.with_suffix(".bc")
                subprocess.run([*command, "-emit-llvm", "-c", source, "-o", ir], check=True)
                subprocess.run(["clang", "--target=i686-pc-windows-msvc", "-O2", "-c", ir, "-o", obj], check=True)
                refs = subprocess.check_output(["llvm-nm", "-u", obj], text=True)
                if "__except_handler3" not in refs or "__chkstk" in refs:
                    raise ValueError(f"Unexpected x86 SEH references in {name}")
            else:
                subprocess.run([*command, "-c", source, "-o", obj], check=True)
            return obj

        with ThreadPoolExecutor(self.jobs) as pool:
            return list(pool.map(compile_one, tasks))


def apply_patch(component):
    suffix = "" if component == "core" else "-" + component
    patch = Path(__file__).resolve().parent / f"patches/python-longreach{suffix}.patch"
    marker = P / (".longreach-" + component)
    if not marker.exists():
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", patch], cwd=P, check=True)
        marker.write_text(sha256(patch))
    if marker.read_text() != sha256(patch):
        raise ValueError("Start a clean build after changing the CPython patch")
    return patch


def build(arch, jobs):
    prepare_core()
    patch = apply_patch("core")
    builder = PythonBuilder(CoreCompiler(arch, jobs))
    objects, _ = builder.compile_project("pythoncore", ["Py_BUILD_CORE", "Py_BUILD_CORE_BUILTIN", "Py_ENABLE_SHARED"])
    expected = 234 if arch == "x86" else 236
    if len(set(objects)) != expected or len(objects) != expected:
        raise ValueError("Unexpected CPython core source inventory")
    archive = B / "python-core.a"
    subprocess.run(["llvm-ar", "rcsD", archive, *objects], check=True)
    return {"core_objects": len(objects), "archive_sha256": sha256(archive), "patch_sha256": sha256(patch)}


# Names, including data, in the two Release DLLs for CPython 3.14.6.
EXPORT_HASHES = {
    "python314.dll": "47a5e285b4a72e9eda8f918c73e6f857cd9dfcbcaa903eca7ec26cf75f54bf6a",
    "python3.dll": "b4447db3295c1f349ac44487b84fcc6f81bac67a84f67ac7a3568da47a68cfd8",
}


def export_names(dll):
    from check_yy_abi import read_exports
    import hashlib

    names = set(read_exports(dll).names)
    digest = hashlib.sha256("".join(name + "\n" for name in sorted(names)).encode()).hexdigest()
    if digest != EXPORT_HASHES[dll.name]:
        raise ValueError(f"{dll.name}: Python ABI differs from the pinned release")
    return names


def link(arch, mingw, output):
    from longreach_link import Linker, run

    linker = Linker(arch, B / "dll-startup")
    support = linker.prepare(mingw)
    output.mkdir(exist_ok=True, parents=True)
    library = output / "python314.lib"
    core = output / "python314.dll"
    objects = ["-Wl,--whole-archive", B / "python-core.a", "-Wl,--no-whole-archive"]
    if arch == "x86":
        compat = output / "python-xp-wide.o"
        run("target-cc", "-O2", "-c", Path(__file__).parent / "compat/python_xp_wide.c", "-o", compat)
        objects.append(compat)
    linker.link(
        core,
        objects,
        [B / "zlib-build/libz.a", "-loleaut32", "-lshlwapi"],
        import_library=library,
    )
    names = export_names(core)
    # PCbuild uses MS linker pragmas to forward the stable ABI. Translate
    # the pinned list into a module definition, preserving the DATA flags.
    stable = output / "python3.dll"
    definition = output / "python3.def"
    source = (P / "PC/python3dll.c").read_text()
    entries = re.findall(r"^EXPORT_(FUNC|DATA)\((\w+)\)", source, re.M)
    definition.write_text(
        "LIBRARY python3\nEXPORTS\n"
        + "".join(" " + n + "=python314." + n + (" DATA" if kind == "DATA" else "") + "\n" for kind, n in entries)
    )
    linker.link(stable, [definition], use_yy=False)
    stable_names = export_names(stable)
    details = subprocess.check_output(["llvm-readobj", "--coff-exports", stable], text=True)
    forwarders = dict(re.findall(r"  Name: (\w+)\s+ForwardedTo: python314\.(\w+)\s*}", details))
    if forwarders != {name: name for name in stable_names}:
        raise ValueError("Invalid stable ABI forwarders")
    # The upstream stable ABI includes two debug-only names in Release.
    if stable_names - names != {"_Py_RefTotal", "_Py_NegativeRefcount"}:
        raise ValueError("Unexpected missing stable ABI exports")
    for gui in (False, True):
        exe = output / ("pythonw.exe" if gui else "python.exe")
        source = P / ("PC/WinMain.c" if gui else "Programs/python.c")
        obj = exe.with_suffix(".o")
        defines = [] if gui else ["-DPy_BUILD_CORE", "-D_CONSOLE"]
        run(
            "target-cc",
            "-O2",
            "-DNDEBUG",
            "-DWIN32",
            *defines,
            "-I",
            P / "Include",
            "-I",
            P / "PC",
            "-c",
            source,
            "-o",
            obj,
        )
        linker.link(exe, [obj], [library], wide=True, gui=gui, use_yy=False)
    support["exports"] = {core.name: len(names), stable.name: len(stable_names)}
    return support
