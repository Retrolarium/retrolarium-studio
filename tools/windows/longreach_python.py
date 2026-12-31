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

    def compile(self, label, tasks):
        folder = B / "objects" / label
        folder.mkdir(parents=True, exist_ok=True)
        seh = seh_header(folder)

        def compile_one(task):
            source, includes, defines, options = task
            name = source.name
            obj = folder / (source.relative_to(P).as_posix().replace("/", "_") + ".obj")
            command = [
                "target-cc",
                "-O2",
                "-DNDEBUG",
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
            if name == "mmapmodule.c":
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
            if self.arch == "x86" and name == "mmapmodule.c":
                # Clang 21's GNU i686 backend leaves the SEH table labels
                # undefined. Preserve GNU headers and frontend ABI in IR.
                # Only the LLVM COFF code generator needs the MS SEH target.
                ir = obj.with_suffix(".bc")
                subprocess.run([*command, "-emit-llvm", "-c", source, "-o", ir], check=True)
                subprocess.run(["clang", "--target=i686-pc-windows-msvc", "-O2", "-c", ir, "-o", obj], check=True)
                refs = subprocess.check_output(["llvm-nm", "-u", obj], text=True)
                if "__except_handler3" not in refs:
                    raise ValueError("Missing x86 mmap SEH handler")
            else:
                subprocess.run([*command, "-c", source, "-o", obj], check=True)
            return obj

        with ThreadPoolExecutor(self.jobs) as pool:
            return list(pool.map(compile_one, tasks))


def build(arch, jobs):
    prepare_core()
    patch = Path(__file__).resolve().parent / "patches/python-longreach.patch"
    marker = P / ".longreach-core"
    if not marker.exists():
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", patch], cwd=P, check=True)
        marker.write_text(sha256(patch))
    if marker.read_text() != sha256(patch):
        raise ValueError("Start a clean build after changing the CPython patch")
    builder = PythonBuilder(CoreCompiler(arch, jobs))
    objects, _ = builder.compile_project("pythoncore", ["Py_BUILD_CORE", "Py_BUILD_CORE_BUILTIN", "Py_ENABLE_SHARED"])
    expected = 234 if arch == "x86" else 236
    if len(set(objects)) != expected or len(objects) != expected:
        raise ValueError("Unexpected CPython core source inventory")
    archive = B / "python-core.a"
    subprocess.run(["llvm-ar", "rcsD", archive, *objects], check=True)
    return {"core_objects": len(objects), "archive_sha256": sha256(archive), "patch_sha256": sha256(patch)}
