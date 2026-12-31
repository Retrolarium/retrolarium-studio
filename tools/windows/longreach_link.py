"""LLVM COFF support for the compact Longreach SDK, including DLL and wide startup."""

from pathlib import Path
import re
import subprocess

from common import sha256
from check_yy_abi import PROFILES

RECIPE = Path(__file__).resolve().parent
SYSROOT = Path("/opt/sysroot-xp")
SDK = Path("/opt/h5")
RUNTIME = Path("/opt/llvm-runtime-xp")


def run(*args, cwd=None):
    subprocess.run([str(x) for x in args], cwd=cwd, check=True)


def yy_contract(arch):
    definition = RECIPE / "compat" / f"yy-{arch}.def"
    library, header, *lines = definition.read_text().splitlines()
    names = [line.strip() for line in lines]
    expected = dict(PROFILES.values())[arch]
    if (
        (library, header) != ("LIBRARY retrolarium_yy", "EXPORTS")
        or len(set(names)) != expected
        or len(names) != expected
    ):
        raise ValueError(f"Unexpected YY-Thunks contract for {arch}")
    syntax = r"[A-Za-z]\w*" + (r"@\d+" if arch == "x86" else "")
    if not all(re.fullmatch(syntax, n) for n in names):
        raise ValueError("Invalid YY-Thunks export decoration")
    return definition, set(names)


class Linker:
    def __init__(self, arch, directory):
        self.arch = arch
        self.root = directory
        self.cpu = "i686" if arch == "x86" else "x86_64"
        self.machine = "i386" if arch == "x86" else "i386:x86-64"
        self.yy = self.root / "yy.a"

    def import_library(self, definition, dest, dll):
        run("llvm-dlltool", "-m", self.machine, "-d", definition, "-D", dll, "-l", dest)

    def prepare(self, mingw):
        self.root.mkdir(exist_ok=True, parents=True)
        run("tar", "-xzf", mingw, "--strip-components=2", "mingw-w64-5.0.3/mingw-w64-crt", cwd=self.root)
        options = [
            "-Iinclude",
            "-D_CRTBLD",
            "-U__CRTDLL__",
            "-D__MSVCRT__",
            "-D_SYSCRT=1",
            "-DCRTDLL=1",
            "-Wno-ignored-attributes",
            "-Wno-deprecated-declarations",
            "-Wno-incompatible-pointer-types",
        ]
        for name in ("crtdll", "dllentry", "dllmain", "ucrtexe", "crt0_w"):
            run("target-cc", *options, "-O2", "-c", "crt/" + name + ".c", "-o", name + ".o", cwd=self.root)
        run("llvm-ar", "rcsD", "dll.a", "dllentry.o", "dllmain.o", cwd=self.root)
        # Build the missing math objects with the same compiler and headers.
        for file in ("copysign.c", "s_erf.c", "fma.S"):
            run("target-cc", "-Iinclude", "-O2", "-fno-builtin", "-c", "math/" + file, "-o", file + ".o", cwd=self.root)
        run("llvm-ar", "rcsD", "math.a", "copysign.c.o", "s_erf.c.o", "fma.S.o", cwd=self.root)
        definition, self.exports = yy_contract(self.arch)
        self.import_library(definition, self.yy, "retrolarium_yy.dll")
        if self.arch == "x64":
            self.import_library(self.root / "lib64/bcrypt.def", self.root / "bcrypt.a", "bcrypt.dll")
        return {
            "mingw_sha256": sha256(mingw),
            "yy_exports": len(self.exports),
            "yy_contract_sha256": sha256(definition),
        }

    def link(self, output, objects, libraries=(), *, wide=False, gui=False, import_library=None, use_yy=True):
        # The SDK's executable driver always inserts crt2.o. Select exactly
        # one startup here and keep the SDK's CRT manifest before libmingwex.
        builtins = "i386" if self.arch == "x86" else "x86_64"
        major, minor = (5, 1) if self.arch == "x86" else (6, 1)
        flags = [
            "--no-insert-timestamp",
            "--gc-sections",
            "--error-limit=0",
            f"--major-os-version,{major}",
            f"--minor-os-version,{minor}",
            f"--major-subsystem-version,{major}",
            f"--minor-subsystem-version,{minor}",
            "-Map",
            str(output.with_suffix(".map")),
        ]
        if import_library:
            flags += ["--out-implib", str(import_library)]
        startup = [self.root / "ucrtexe.o"] if wide else ["-shared", self.root / "crtdll.o"]
        if gui:
            startup += ["-mwindows", self.root / "crt0_w.o"]
        deps = [self.yy] if use_yy else []
        if use_yy and self.arch == "x64":
            deps.append(self.root / "bcrypt.a")
        extra = [] if self.arch == "x86" else [SYSROOT / "lib/longreach-h5-wcsnlen.lib"]
        manifest = [SDK / name for name in (SDK / "link.rsp").read_text().splitlines()]
        run(
            "clang",
            "--no-default-config",
            "--target=" + self.cpu + "-w64-windows-gnu",
            "--sysroot=" + str(SYSROOT),
            "-nostdlib",
            "-static",
            "-fuse-ld=lld",
            "-Wl," + ",".join(flags),
            *startup,
            "-L" + str(SYSROOT / "lib"),
            *objects,
            *deps,
            *libraries,
            self.root / "math.a",
            self.root / "dll.a",
            "-lwinpthread",
            "-lmingw32",
            RUNTIME / f"resource/lib/windows/libclang_rt.builtins-{builtins}.a",
            *extra,
            *manifest,
            "-lmingwex",
            "-lmsvcrt",
            "-lmpr",
            "-luserenv",
            "-lversion",
            "-lnetapi32",
            "-lws2_32",
            "-ladvapi32",
            "-lkernel32",
            "-lole32",
            "-lshell32",
            "-luuid",
            "-luser32",
            "-lwinmm",
            "-lpsapi",
            "-lgdi32",
            "-o",
            output,
        )
