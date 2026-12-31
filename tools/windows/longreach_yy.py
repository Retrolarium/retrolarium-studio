"""Build the complete pinned YY-Thunks DLL with LLVM and the Longreach SDK."""

import json
from pathlib import Path
import re
import subprocess

from check_yy_abi import read_exports
from common import B, prepare_sources, sha256
from longreach_link import Linker, RECIPE, RUNTIME, run, yy_contract
from longreach_python import seh_header


def normalize(src):
    # The upstream project and installed SDK were designed for a case-insensitive filesystem.
    system = Path("/opt/sysroot-xp/include")
    files = {p.relative_to(system).as_posix().lower() for p in system.rglob("*") if p.is_file()}

    def fix(m):
        name = m[2].replace(chr(92), "/")
        if name.lower() in files or name.lower() == "shellscalingapi.h":
            name = name.lower()
        return m[1] + name

    for folder in ("Shared", "Thunks"):
        for p in (src / folder).rglob("*"):
            if p.suffix.lower() not in (".h", ".cpp", ".hpp", ".inl"):
                continue
            s = p.read_bytes().decode("utf-8-sig", errors="surrogateescape")
            t = re.sub(r'^([ \t]*#[ \t]*include[ \t]*[<"])([^>"]+)', fix, s, flags=re.M)
            p.write_bytes(t.replace("\r\n", "\n").encode("utf-8", errors="surrogateescape"))


def annotations(src):
    # Scope the old WDK annotations to the single header that needs them.
    annotations = "_Frees_ptr_opt_ __post_invalid __reserved __in __out __in_opt __out_opt __inout __inout_opt __kernel_entry __drv_sameIRQL _IRQL_requires_same_ __drv_typeConst".split()
    calls = "_Out_writes_bytes_opt_ _IRQL_requires_max_ _IRQL_requires_ _IRQL_requires_min_ __in_bcount __in_bcount_opt __in_ecount __in_ecount_opt __inout_ecount __out_bcount __out_bcount_opt __drv_allocatesMem __drv_freesMem __drv_functionClass __drv_maxIRQL __drv_strictTypeMatch __drv_valueIs __drv_when".split()
    header = src / "Shared/km.h"
    text = header.read_text()
    prologue = ""
    epilogue = ""
    for n in annotations + calls:
        prologue += (
            f'#pragma push_macro("{n}")\n#ifndef {n}\n#define {n}' + ("(...)" if n in calls else "") + "\n#endif\n"
        )
        epilogue += f'#pragma pop_macro("{n}")\n'
    header.write_text(text.replace("#include <winnt.h>", "#include <winnt.h>\n" + prologue) + "\n" + epilogue)


def overlay(folder, archive):
    # Only use the newer Win32 API headers. Preserve the XP CRT headers,
    # startup, libraries and C++ ABI from the image.
    run("tar", "-xjf", archive, "--strip-components=2", "mingw-w64-v13.0.0/mingw-w64-headers/include", cwd=folder)
    inc = folder / "include"
    compat = folder / "compat"
    compat.mkdir()
    for name in ("knownfolders", "shlguid", "pathcch"):
        (compat / (name + ".h")).write_text(f"#pragma once\n#include_next <{name}.h>\n")
    for name, old, new in [
        ("memoryapi.h", "ReclaimVirtualMemory (PVOID ", "ReclaimVirtualMemory (const void *"),
        (
            "psapi.h",
            "GetWsChangesEx(\n  HANDLE hProcess,\n  PPSAPI_WS_WATCH_INFORMATION_EX lpWatchInfoEx,\n  DWORD cb",
            "GetWsChangesEx(\n  HANDLE hProcess,\n  PPSAPI_WS_WATCH_INFORMATION_EX lpWatchInfoEx,\n  PDWORD cb",
        ),
    ]:
        path = inc / name
        text = path.read_text()
        if text.count(old) != 1:
            raise ValueError(f"Unexpected declaration in {name}")
        path.write_text(text.replace(old, new))
    declarations = {
        "ncryptprotect.h": "#include <ncrypt.h>\ntypedef HANDLE NCRYPT_DESCRIPTOR_HANDLE;",
        "ndfapi.h": "typedef void* NDFHANDLE;",
        "roerrorapi.h": "#include <winstring.h>\nstruct IRestrictedErrorInfo;",
        "windows.graphics.directx.direct3d11.interop.h": "#include <dxgi.h>\n#include <inspectable.h>",
        # The C++ specializations of IReference<BYTE> and IReference<boolean>
        # must be distinct. Both WinRT values are one byte.
        "windows.foundation.h": "#define boolean bool\n#include_next <windows.foundation.h>\n#undef boolean",
        "ascii_compat.h": """#undef UNREFERENCED_PARAMETER
#define UNREFERENCED_PARAMETER(x) ((void)(x))
inline int __ascii_tolower(int c) { return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c; }
inline wchar_t __ascii_towlower(wchar_t c) { return static_cast<wchar_t>(__ascii_tolower(c)); }""",
        "macros.h": """#define _CRT_CONCATENATE_(a,b) a ## b
#define RL_JOIN(a,b) a ## b
#define _CRT_CONCATENATE(a,b) RL_JOIN(a,b)
#define _CRT_WIDE_(x) L ## x
#define _CRT_WIDE(x) _CRT_WIDE_(x)
#define _CRT_STRINGIZE_(x) #x
#define _CRT_STRINGIZE(x) _CRT_STRINGIZE_(x)""",
    }
    for name, text in declarations.items():
        (compat / name).write_text("#pragma once\n" + text + "\n")
    return inc, compat


def compile_yy(arch, folder, archive):
    xp = arch == "x86"
    src = folder / "yy-source/src"
    normalize(src)
    patch = RECIPE / "patches/yy-longreach.patch"
    run("patch", "--batch", "--fuzz=0", "-p1", "-i", patch, cwd=src)
    annotations(src)
    inc, compat = overlay(folder, archive)
    obj = folder / "yy.o"
    ir = folder / "yy.bc"
    run(
        "target-cxx",
        "-fno-autolink",
        "-DUNICODE",
        "-D_UNICODE",
        "-D__MINGW_CXX11_CONSTEXPR=constexpr",
        "-D__MINGW_CXX14_CONSTEXPR=constexpr",
        "-include",
        compat / "macros.h",
        "-U_WIN32_WINNT",
        "-UWINVER",
        "-D_WIN32_WINNT=0x0A00",
        "-DWINVER=0x0A00",
        "-c",
        *(["-emit-llvm", "-D__STRSAFE__NO_INLINE"] if xp else []),
        "-fasync-exceptions",
        "-fno-exceptions",
        "-fno-rtti",
        "-fseh-exceptions",
        "-Oz",
        "-fno-sized-deallocation",
        "-fno-aligned-allocation",
        "-fno-threadsafe-statics",
        "-o",
        ir if xp else obj,
        "-std=c++17",
        "-fms-extensions",
        "-include",
        seh_header(folder),
        "-I",
        compat,
        "-I",
        inc,
        "-I",
        RECIPE / "compat",
        "-I.",
        "-IShared",
        "-DYY_Thunks_Target=" + ("__WindowsNT5_1" if xp else "__WindowsNT6_1"),
        "-DNDEBUG",
        "-Wno-ignored-pragmas",
        "-Wno-inconsistent-dllimport",
        "-Wno-duplicate-decl-specifier",
        "Thunks/YY_Thunks.cpp",
        cwd=src,
    )
    if xp:
        # Clang 21 emits unresolved SEH table labels for the GNU i686 backend.
        # The frontend and linker still use the GNU ABI and only GNU headers.
        run("clang", "--target=i686-pc-windows-msvc", "-march=i686", "-Oz", "-c", ir, "-o", obj)
        refs = subprocess.check_output(["llvm-nm", "-u", obj], text=True)
        if "__except_handler3" not in refs or "___chkstk_ms" in refs:
            raise ValueError("Unexpected 32-bit Windows SEH or stack probe ABI")
    return obj


def esent(folder, obj):
    # ESENT exported the ANSI functions without the A suffix on XP.
    # Limit the aliases to functions actually used by this build.
    refs = set(subprocess.check_output(["llvm-nm", "-u", obj], text=True).split())
    asm = [".def @feat.00; .scl 3; .type 0; .endef", ".set @feat.00, 1"]
    imports = set()
    for line in (folder / "yy-source/src/def/x86/esent.def").read_text(encoding="utf-8-sig").splitlines():
        if "=" not in line or line.lstrip().startswith(";"):
            continue
        public, old = line.strip().split("=")
        if not re.fullmatch(r"Jet\w+@\d+", old) or not re.fullmatch(r"Jet\w+@\d+", public):
            raise ValueError(line)
        if "_" + public not in refs and "__imp__" + public not in refs:
            continue
        imports.add(old.split("@")[0])
        asm += [
            ".text",
            f'.globl "_{public}"',
            f'"_{public}":',
            f'jmp "_{old}"',
            '.section .rdata,"dr"',
            f'.globl "__imp__{public}"',
            f'"__imp__{public}":',
            f'.long "_{old}"',
        ]
    (folder / "esent.s").write_text("\n".join(asm) + "\n")
    run("target-cc", "-c", folder / "esent.s", "-o", folder / "esent.o")
    return imports


def libraries(linker, folder):
    xp = linker.arch == "x86"
    libs = [
        RUNTIME / "lib/libc++abi.a",
        RUNTIME / "lib/libunwind.a",
        "-loleaut32",
        "-liphlpapi",
        "-lshlwapi",
        "-ldnsapi",
        "-lcrypt32",
        "-lsetupapi",
        "-lcomctl32",
        "-lwtsapi32",
    ]
    modules = (
        ["pdh", "winhttp", "credui", "dbghelp", "uxtheme", "powrprof", "esent"]
        if xp
        else ["winhttp", "powrprof", "dxgi", "mfplat"]
    )
    for name in modules:
        source = linker.root / ("lib32" if xp else "lib64") / (name + ".def")
        dest = folder / (name + ".a")
        run(
            "llvm-dlltool", "-m", linker.machine, "-d", source, "-D", name + ".dll", "-l", dest, *(["-k"] if xp else [])
        )
        libs.append(dest)
    if xp:
        # The XP shell exports SHSetFolderPathW only by ordinal. Keep the
        # same ordinal as the pre-Longreach client import library.
        definition = folder / "folders.def"
        definition.write_text("LIBRARY SHELL32.dll\nEXPORTS\nSHSetFolderPathW@16 @232 NONAME\n")
        linker.import_library(definition, folder / "folders.a", "shell32.dll")
        libs.append(folder / "folders.a")
    else:
        definition = folder / "dpi.def"
        definition.write_text(
            "LIBRARY USER32.dll\nEXPORTS\nPhysicalToLogicalPoint\nLogicalToPhysicalPoint\nSetProcessDPIAware\nIsProcessDPIAware\n"
        )
        linker.import_library(definition, folder / "dpi.a", "user32.dll")
        libs.append(folder / "dpi.a")
    return libs


def validate_startup(start, link_map, headers):
    entry = re.search(r"AddressOfEntryPoint: (0x[0-9A-Fa-f]+)", headers)
    symbol = re.search(r"^([0-9a-fA-F]+)\s+\S+\s+\d+\s+" + re.escape(start) + r"$", link_map, re.M)
    if not entry or not symbol or int(entry[1], 16) != int(symbol[1], 16):
        raise ValueError("Missing or incorrect YY DLL entry point")
    tables = re.findall(r"\(\.YYThr\$(AA[ABC][01])\)", link_map)
    if tables not in (["AAA0", "AAA1", "AAB0", "AAC0"], ["AAA0", "AAA1", "AAB0", "AAB1", "AAC0"]):
        raise ValueError("Unexpected YY initializer order")
    return tables


def validate_dll(dll, start):
    link_map = dll.with_suffix(".map").read_text(errors="replace")
    headers = subprocess.check_output(["llvm-readobj", "--file-headers", "--sections", dll], text=True)
    sections = re.split(r"\n  Section \{", headers)[1:]
    for name, writable in ((".YYThr", False), (".YYThu", True)):
        matches = [s for s in sections if f"Name: {name} " in s]
        if len(matches) != 1 or ("IMAGE_SCN_MEM_WRITE" in matches[0]) != writable:
            raise ValueError(f"Incorrect YY section attributes for {name}")
    return validate_startup(start, link_map, headers)


def build(arch, output, verified_input, check_executable):
    xp = arch == "x86"
    folder = B / "longreach-yy"
    folder.mkdir()
    verified_input("yy")
    lock = json.loads((RECIPE / "inputs.lock.json").read_text())
    prepare_sources(lock, ("yy",), folder)
    obj = compile_yy(arch, folder, verified_input("mingw13"))
    linker = Linker(arch, folder / "startup")
    linker.prepare(verified_input("mingw5"))
    bridge = folder / "bridge.o"
    run("target-cc", "-Os", "-c", RECIPE / "compat/yy_startup.c", "-o", bridge)
    definition, expected = yy_contract(arch)
    objects = [obj, bridge, definition]
    if xp:
        jets = esent(folder, obj)
        objects.append(folder / "esent.o")
    start = "_DllMainCRTStartupForYY_Thunks@12" if xp else "DllMainCRTStartupForYY_Thunks"
    libs = libraries(linker, folder)
    output.mkdir(exist_ok=True, parents=True)
    dll = output / "retrolarium_yy.dll"
    linker.link(dll, objects, ["-Wl,--entry," + start, *libs], use_yy=False)
    info = check_executable(dll, arch)
    abi = read_exports(dll)
    if set(abi.names) != expected or abi.forwarders or abi.ordinal_only or abi.arch != arch:
        raise ValueError("Unexpected YY exports")
    if xp and "#232" not in info["imports"].get("shell32.dll", []):
        raise ValueError("XP requires the ordinal-only SHSetFolderPathW import")
    if xp and (len(jets) != 8 or set(info["imports"].get("esent.dll", [])) != jets):
        raise ValueError("XP requires the original unsuffixed ESENT imports")
    return {
        "tables": validate_dll(dll, start),
        "file": info,
        "exports": len(expected),
        "patch_sha256": sha256(RECIPE / "patches/yy-longreach.patch"),
    }
