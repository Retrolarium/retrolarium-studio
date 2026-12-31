"""Pinned inputs and source-built YY compatibility runtime for Windows packages."""

import hashlib
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from msvc import LLVM, run

B = Path("/build")
INPUTS = Path("/inputs")
R = Path(__file__).resolve().parent


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def unpack(archive, destination):
    if destination.exists():
        return
    destination.mkdir()
    run("tar", "-xzf", archive, "--strip-components=1", "-C", destination)


def prepare(arch, lock):
    for item in lock["downloads"].values():
        if sha256(INPUTS / item["file"]) != item["sha256"]:
            raise ValueError("Input hash: " + item["file"])
    unpack(INPUTS / "xwin.tar.gz", B / "xwin")
    cache = B / "xwin-cache/dl"
    cache.mkdir(parents=True, exist_ok=True)
    vendor = lock["catalog_vendor_sha256"]
    shutil.copyfile(INPUTS / "vs-catalog.vsman", cache / ("pkg_manifest_" + vendor + ".vsman"))
    sdkarch = "x86" if arch == "x86" else "x86_64"
    if not (B / "xwin-sdk/crt/lib" / sdkarch / "libcmt.lib").exists():
        run(
            B / "xwin/xwin",
            "--accept-license",
            "--arch",
            sdkarch,
            "--manifest",
            R / "sdk-channel.json",
            "--cache-dir",
            B / "xwin-cache",
            "--sdk-version",
            lock["sdk_version"],
            "--crt-version",
            lock["crt_version"],
            "splat",
            "--output",
            B / "xwin-sdk",
        )
    prepare_sources(lock, ("yy", "mame", "sdl", "python"))


def prepare_sources(lock, names, base=B, *, longreach_crt=False):
    destinations = set()
    for name in names:
        destination = base / ({"yy": "yy-source", "sdl": "sdl-source"}.get(name, name))
        destinations.add(destination.name)
        unpack(INPUTS / lock["downloads"][name]["file"], destination)
    for name, patches in [
        ("yy-source", ["yy-clang.patch", "yy-sdk-types.patch", "yy-section-order.patch"]),
        (
            "mame",
            ["mame-xp-audio.patch", "mame-xp-task-dialog.patch", "mame-xp-runtime.patch", "mame-lua-utf8.patch"],
        ),
    ]:
        if name not in destinations:
            continue
        source = base / name
        if name == "mame" and longreach_crt:
            patches.append("mame-bx-stat.patch")
        for patch in patches:
            file = R / "patches" / patch
            marker = source / (".retrolarium-" + patch + ".sha256")
            expected = sha256(file)
            if marker.exists():
                if marker.read_text() != expected:
                    raise ValueError("Patch changed: use a new cache volume")
                # Later patches may intentionally modify this patch's context.
                continue
            for rel in re.findall(r"^--- a/(.+)$", file.read_text(), re.M):
                path = source / rel
                raw = path.read_bytes()
                normalized = raw.decode("utf-8-sig").replace("\r\n", "\n").encode("utf-8")
                if raw != normalized:
                    path.write_bytes(normalized)
            reverse = subprocess.run(
                ["git", "apply", "--reverse", "--check", str(file)],
                cwd=source,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if reverse.returncode:
                run("patch", "--forward", "--batch", "--fuzz=0", "-p1", "-i", file, cwd=source)
            subprocess.run(
                ["git", "apply", "--reverse", "--check", str(file)],
                cwd=source,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            marker.write_text(expected)
    if "yy" not in names:
        return
    source = base / "yy-source"
    project = source / "src/YY-Thunks.UnitTest/YY-Thunks.UnitTest.vcxproj"
    headers = [
        n.attrib["Include"]
        for n in ET.parse(project).findall(".//{*}ClInclude")
        if n.attrib.get("Include", "").startswith("..\\Thunks\\") and n.attrib["Include"].endswith(".hpp")
    ]
    if len(headers) != 92:
        raise ValueError("Upstream YY production include order changed")
    (source / "src/Thunks/YY_Thunks_List.hpp").write_text(
        "".join(
            '#include "'
            + (project.parent / h.replace("\\", "/")).resolve().relative_to(source / "src").as_posix()
            + '"\n'
            for h in headers
        )
    )


def yy(c, out):
    folder = B / "yy-link"
    folder.mkdir(exist_ok=True)
    out.mkdir(exist_ok=True)
    obj = folder / "YY_Thunks.obj"
    target = "__WindowsNT5_1" if c.arch == "x86" else "__WindowsNT6_1"
    flags = [
        f"--target={c.target}",
        "/c",
        "/O1",
        "/Os",
        "/Oi",
        "/GS-",
        "/std:c++17",
        "/utf-8",
        "/Zc:sizedDealloc-",
        "/Zc:tlsGuards-",
        "/Zc:alignedNew-",
        "/MT",
        "/Zl",
        "/Brepro",
        "/DNDEBUG",
        "/DYY_Thunks_Target=" + target,
        "-Wno-inconsistent-dllimport",
        "-Wno-duplicate-decl-specifier",
    ]
    if c.arch == "x86":
        flags += ["/arch:IA32", "/clang:-march=i686"]
    run(
        LLVM / "clang-cl",
        *flags,
        *["/imsvc" + str(p) for p in c.includes],
        "/I/build/yy-source/src",
        "/I/build/yy-source/src/Shared",
        "/Fo" + str(obj),
        "/Tp/build/yy-source/src/Thunks/YY_Thunks.cpp",
    )
    sections = subprocess.check_output([LLVM / "llvm-readobj", "--sections", obj], text=True)
    tables = set()
    for section in re.split(r"\n  Section \{", sections)[1:]:
        match = re.search(r"Name: (\.YYThr\$AA[ABC][01]) ", section)
        if match:
            tables.add(match[1])
            if "IMAGE_SCN_MEM_WRITE" in section:
                raise ValueError("YY initializer table must be readonly")
    if not {".YYThr$AAA0", ".YYThr$AAA1", ".YYThr$AAB0", ".YYThr$AAC0"} <= tables:
        raise ValueError("Missing YY initializer bounds")
    nm = subprocess.check_output([LLVM / "llvm-nm", "--defined-only", obj], text=True)
    pattern = r"^\S+ T _([A-Za-z][A-Za-z0-9_]*@\d+)$" if c.arch == "x86" else r"^\S+ T ([A-Z][A-Za-z0-9_]*)$"
    exclude = "DllMainCRTStartupForYY_Thunks@12" if c.arch == "x86" else "DllMainCRTStartupForYY_Thunks"
    symbols = sorted(set(re.findall(pattern, nm, re.M)) - {exclude})
    required = [
        "PathCchCombineEx",
        "PathCchSkipRoot",
        "GetDpiForMonitor",
        "GetDpiForWindow",
        "GetSystemTimePreciseAsFileTime",
    ]
    plain = {re.sub(r"@\d+$", "", name) for name in symbols}
    if not set(required) <= plain:
        raise ValueError("YY public export inventory is incomplete")
    prefix = "_" if c.arch == "x86" else ""
    definitions = folder / "yy.def"
    definitions.write_text(
        "LIBRARY retrolarium_yy\nEXPORTS\n" + "".join(" " + s + "=" + prefix + s + "\n" for s in symbols)
    )
    # Preserve case-sensitive library names from source pragmas on Linux.
    files = {}
    for root in c.libdirs:
        for path in sorted(root.iterdir()):
            if path.is_file():
                files.setdefault(path.name.lower(), path.resolve())
    aliases = folder / "libraries"
    aliases.mkdir(exist_ok=True)
    directives = subprocess.check_output([LLVM / "llvm-readobj", "--coff-directives", obj], text=True)
    for quoted, plain in re.findall(r'/DEFAULTLIB:(?:"([^"]+)"|(\S+))', directives, re.IGNORECASE):
        name = quoted or plain
        if not name.lower().endswith(".lib"):
            name += ".lib"
        if "/" in name or "\\" in name:
            raise ValueError(name)
        link = aliases / name
        if not link.exists():
            link.symlink_to(files[name.lower()])
    asm = [".def @feat.00; .scl 3; .type 0; .endef", ".set @feat.00, 1"] if c.arch == "x86" else []
    esent_lines = (
        (B / "yy-source/src/def/x86/esent.def").read_text(encoding="utf-8-sig").splitlines() if c.arch == "x86" else []
    )
    for line in esent_lines:
        if "=" not in line or line.lstrip().startswith(";"):
            continue
        public, old = line.strip().split("=")
        if not re.fullmatch(r"\w+(?:@\d+)?", public) or not re.fullmatch(r"\w+(?:@\d+)?", old):
            raise ValueError(line)
        imp = "__imp__" if c.arch == "x86" else "__imp_"
        asm += [
            ".text",
            f'.globl "{prefix + public}"',
            f'"{prefix + public}":',
            f'jmp "{prefix + old}"',
            '.section .rdata,"dr"',
            f'.globl "{imp + public}"',
            f'"{imp + public}":',
            (".long " if c.arch == "x86" else ".quad ") + f'"{prefix + old}"',
        ]
    (folder / "esent.s").write_text("\n".join(asm or [".text"]) + "\n")
    run(LLVM / "clang", "--target=" + c.target, "-c", folder / "esent.s", "-o", folder / "esent.obj")
    run(
        LLVM / "clang-cl",
        "--target=" + c.target,
        "/c",
        "/MT",
        "/O2",
        "/Brepro",
        *["/imsvc" + str(p) for p in c.includes],
        "/Fo" + str(folder / "bridge.obj"),
        "/Tc/recipe/compat/bridge.c",
    )
    entry = ["/entry:DllMainCRTStartupForYY_Thunks"]
    if c.arch == "x86":
        entry += ["/alternatename:_YY_ThunksOriginalDllMainCRTStartup@12=__DllMainCRTStartup@12"]
    else:
        entry += ["/alternatename:YY_ThunksOriginalDllMainCRTStartup=_DllMainCRTStartup"]
    run(
        LLVM / "lld-link",
        "/nologo",
        "/dll",
        "/machine:" + ("x86" if c.arch == "x86" else "x64"),
        "/subsystem:windows," + ("5.01" if c.arch == "x86" else "6.01"),
        "/Brepro",
        "/opt:ref,icf",
        *entry,
        *["/libpath:" + str(p) for p in [aliases, *c.libdirs]],
        "/def:" + str(definitions),
        "/out:" + str(out / "retrolarium_yy.dll"),
        "/implib:" + str(folder / "yy-lld.lib"),
        folder / "bridge.obj",
        folder / "esent.obj",
        obj,
    )
    # The public DLL export names omit the C symbol's leading underscore on
    # x86. Build the client import archive explicitly so its COFF symbols keep
    # that underscore, while referring to exactly those public export names.
    full = folder / "yy-imports.def"
    full.write_text("LIBRARY retrolarium_yy\nEXPORTS\n" + "".join(" " + s + "\n" for s in symbols))
    run(
        LLVM / "llvm-dlltool",
        "-m",
        "i386" if c.arch == "x86" else "i386:x86-64",
        "-d",
        full,
        "-l",
        folder / "yy.lib",
        "-D",
        "retrolarium_yy.dll",
    )
    prepare_mame_imports(c.arch, symbols)
    shutil.copyfile(definitions, out / "yy.def")
    return out / "retrolarium_yy.dll"


def prepare_mame_imports(arch, symbols):
    imports = (R / "compat/bridge-import.def").read_text().replace("retrolarium_yy_xp", "retrolarium_yy")
    if arch == "x64":
        imports = re.sub(r"@\d+", "", imports)
    imports = (
        "\n".join(
            line
            for line in imports.splitlines()
            if not re.fullmatch(r"\s*\w+(?:@\d+)?\s*", line) or line.strip() in symbols or line.strip() == "EXPORTS"
        )
        + "\n"
    )
    bridge = B / "yybridge"
    bridge.mkdir(exist_ok=True)
    (bridge / "mame.def").write_text(imports)
    run(
        LLVM / "llvm-dlltool",
        "-m",
        "i386" if arch == "x86" else "i386:x86-64",
        "-d",
        bridge / "mame.def",
        "-l",
        bridge / "libyybridge.a",
        "-D",
        "retrolarium_yy.dll",
    )
    shutil.copyfile(bridge / "libyybridge.a", bridge / "libshcore.a")
    return bridge
