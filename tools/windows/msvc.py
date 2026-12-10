"""Linux LLVM helpers for the Windows C ABI; no Windows programs are run."""

import re
import subprocess
from pathlib import Path

LLVM = Path("/opt/llvm-21/bin")


def run(*args, cwd=None):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), cwd=cwd, check=True)


class Compiler:
    def __init__(self, arch, jobs=4, root=Path("/build")):
        self.arch, self.jobs, self.root = arch, jobs, root
        self.target = "i686-pc-windows-msvc" if arch == "x86" else "x86_64-pc-windows-msvc"
        self.sdk = root / "xwin-sdk"
        sdkarch = "x86" if arch == "x86" else "x86_64"
        self.libdirs = [self.sdk / p / sdkarch for p in ["crt/lib", "sdk/lib/um", "sdk/lib/ucrt"]]
        self.includes = [
            self.sdk / p
            for p in [
                "crt/include",
                "sdk/include/ucrt",
                "sdk/include/shared",
                "sdk/include/um",
                "sdk/include/winrt",
                "sdk/include/cppwinrt",
            ]
        ]
        self.flags = [
            f"--target={self.target}",
            "/nologo",
            "/O2",
            "/MT",
            "/utf-8",
            "/Brepro",
            "/DNDEBUG",
            "/DWIN32",
            "/D_CRT_SECURE_NO_WARNINGS",
            "/EHa",
            "-Wno-incompatible-pointer-types-discards-qualifiers",
            "-Wno-pointer-sign",
        ]
        if arch == "x86":
            self.flags += ["/arch:IA32", "/clang:-march=i686"]
        self.flags += ["/imsvc" + str(p) for p in self.includes]

    def compile(self, label, tasks):
        """Use Ninja's MSVC header dependency reader for incremental rebuilds."""
        folder = self.root / "objects" / label
        folder.mkdir(parents=True, exist_ok=True)
        rows = [
            "rule cc",
            f"  command = {LLVM}/clang-cl @$out.rsp",
            "  deps = msvc",
            "  msvc_deps_prefix = Note: including file:",
            "  rspfile = $out.rsp",
            "  rspfile_content = $flags /showIncludes /c /Fo$out /Tc$in",
        ]
        objects = []
        for i, task in enumerate(tasks):
            source, includes, defines, options = task
            source = Path(source).resolve()
            obj = folder / (str(i) + "-" + source.stem + ".obj")
            flags = self.flags + ["/I" + str(Path(p).resolve()) for p in includes]
            flags += ["/D" + p for p in defines] + list(options)
            text = subprocess.list2cmdline(flags).replace("$", "$$")
            rows += [f"build {obj}: cc {source}", f"  flags = {text}"]
            objects.append(obj)
        (folder / "build.ninja").write_text("\n".join(rows) + "\n")
        run("ninja", "-C", folder, "-j", self.jobs)
        return objects

    def archive(self, path, objects):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        # llvm-ar writes COFF archives, including long symbol names.
        run(LLVM / "llvm-ar", "rcsD", path, *objects)
        return path

    def link(self, path, objects, libraries=(), dll=True, definitions=None, gui=False):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # SDK #pragma comment(lib) spelling is case-insensitive on Windows.
        # Reproduce that lookup with links to the original pinned Linux files.
        aliases = self.root / "msvc-library-aliases"
        aliases.mkdir(exist_ok=True)
        known = {p.name.lower(): p.resolve() for d in self.libdirs for p in d.iterdir() if p.is_file()}
        libraries = [known.get(str(p).lower(), p) for p in libraries]
        directives = subprocess.check_output([LLVM / "llvm-readobj", "--coff-directives", *objects], text=True)
        for quoted, plain in re.findall(r'/DEFAULTLIB:(?:"([^"]+)"|(\S+))', directives, re.I):
            name = quoted or plain
            if not name.lower().endswith(".lib"):
                name += ".lib"
            if "/" in name or "\\" in name:
                raise ValueError(name)
            if name.lower() in known and not (aliases / name).exists():
                (aliases / name).symlink_to(known[name.lower()])
        command = [
            LLVM / "lld-link",
            "/nologo",
            "/Brepro",
            "/incremental:no",
            "/opt:ref,icf",
            "/errorlimit:0",
            "/machine:" + ("x86" if self.arch == "x86" else "x64"),
            "/subsystem:" + ("windows" if dll or gui else "console") + "," + ("5.01" if self.arch == "x86" else "6.01"),
            "/out:" + str(path),
            *["/libpath:" + str(p) for p in [aliases, *self.libdirs]],
        ]
        if dll:
            command += ["/dll", "/implib:" + str(path.with_suffix(".lib"))]
        if definitions:
            command += ["/def:" + str(definitions)]
        command += list(objects) + list(libraries)
        response = path.with_suffix(path.suffix + ".link.rsp")
        response.write_text(subprocess.list2cmdline(list(map(str, command[1:]))))
        run(command[0], "@" + str(response))
        return path
