"""Linux LLVM build stages for the compact Longreach CRT Windows SDKs."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess

from common import INPUTS, sha256, unpack
from pe import inspect
from runtime import unzip


ROOT = Path("/build/longreach")
SDK = Path("/opt/h5")
RECIPE = Path(__file__).resolve().parent


def sdk_identity(arch):
    receipt = json.loads((SDK / "source.json").read_text())
    profile = "xp-" + arch
    if receipt["profile"] != profile or (SDK.parent / "h5-profile").read_text().strip() != profile:
        raise ValueError(f"Expected {profile} SDK")
    manifest = SDK / "libraries.json"
    if receipt["manifest_sha256"] != sha256(manifest):
        raise ValueError("Longreach library manifest differs from SDK receipt")
    descriptor = json.loads(manifest.read_text())
    cpu = "i686" if arch == "x86" else "x86_64"
    if descriptor["variant"] != "compact" or descriptor["target"] != cpu + "-w64-windows-gnu":
        raise ValueError("Unexpected CRT variant or target")
    return receipt


def check_map(path):
    # LLD maps show selected object members and symbols, not just driver arguments.
    contents = path.read_text(errors="replace")
    if re.search(r"(?i)\b(?:libcmt[d]?|libucrt[d]?|libvcruntime[d]?|msvcr100)\.lib\b", contents):
        raise ValueError(f"Microsoft runtime in {path}")
    symbols = sorted(set(re.findall(r"(?m)\s_?(lr_[a-z0-9_]+)$", contents)))
    if not symbols:
        raise ValueError(f"No Longreach CRT symbols selected in {path}")
    return symbols


def check_xp_imports(imports):
    # Missing from the XP SP3 system libraries, even though MinGW provides
    # import declarations for newer releases under the same DLL names.
    absent = {
        "msvcrt.dll": {"wcscat_s", "wcscpy_s", "wcsncpy_s", "wcstok_s", "_wputenv_s"},
        "shell32.dll": {"SHSetFolderPathW"},
    }
    for dll, names in absent.items():
        missing = names.intersection(imports.get(dll, []))
        if missing:
            raise ValueError(f"Unavailable XP imports from {dll}: {sorted(missing)}")


def check_executable(path, arch, *, bootstrap=False):
    entry = inspect(path)
    if entry["machine"] != ("0x14c" if arch == "x86" else "0x8664"):
        raise ValueError(f"Wrong machine for {path}")
    if entry["subsystem_version"] > ([5, 1] if arch == "x86" else [6, 1]):
        raise ValueError(f"Subsystem too new for {path}")
    # Cross-check the DLL list independently of the combined normal/delay thunks.
    details = subprocess.check_output(["llvm-readobj", "--coff-imports", path], text=True)
    imports = {s.lower() for s in re.findall(r"(?m)^  Name: (\S+)$", details)}
    entry["additional_imports"] = sorted(imports.difference(entry["imports"]))
    imports.update(entry["imports"])
    if entry["additional_imports"]:
        role = "bootstrap imports" if bootstrap else "runtime imports"
        raise ValueError(f"Unresolved {role} for {path}: {entry['additional_imports']}")
    if arch == "x86":
        check_xp_imports(entry["imports"])
    if bootstrap:
        allowed = {
            "advapi32.dll",
            "shell32.dll",
            "ole32.dll",
            "comctl32.dll",
            "user32.dll",
            "gdi32.dll",
            "kernel32.dll",
        }
        if "kernel32.dll" not in imports or not imports <= allowed:
            raise ValueError(f"Unexpected bootstrap imports for {path}: {sorted(imports)}")
        return entry
    if "msvcrt.dll" not in imports or any(
        name.startswith(("msvcr", "msvcp", "ucrtbase", "vcruntime", "api-ms-win-crt-")) and name != "msvcrt.dll"
        for name in imports
    ):
        raise ValueError(f"Unexpected runtime for {path}: {sorted(imports)}")
    return entry


def execute(*command, cwd=ROOT, env=None):
    print("+", *command, flush=True)
    subprocess.run(list(map(str, command)), cwd=cwd, env=env, check=True)


def verified_input(name):
    entries = json.loads((RECIPE / "inputs.lock.json").read_text())["downloads"]
    entries.update(json.loads((RECIPE / "longreach-inputs.json").read_text()))
    item = entries[name]
    archive = INPUTS / item["file"]
    if sha256(archive) != item["sha256"]:
        raise ValueError("Source archive differs from lock: " + name)
    return archive


def prerequisites(arch, jobs):
    """Prepare native frozen modules and cross-compile zlib and SDL."""
    import host_python
    import mame

    build = ROOT.parent
    source = verified_input("python")
    unpack(source, build / "python")
    host_python.build(jobs)
    python = build / "python-host/python"
    version = subprocess.check_output(
        [python, "-I", "-S", "-c", "import sys; print(sys.version.split()[0])"], text=True
    ).strip()
    if source.name != f"Python-{version}.tgz":
        raise ValueError("Host interpreter does not match the pinned CPython version")

    unzip(verified_input("zlib").name, build / "zlib")
    execute(
        "cmake",
        "-S",
        build / "zlib",
        "-B",
        build / "zlib-build",
        "-G",
        "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_TOOLCHAIN_FILE=/opt/llvm-runtime-xp/toolchain.cmake",
        "-DZLIB_COMPAT=ON",
        "-DWITH_GTEST=OFF",
        "-DZLIB_ENABLE_TESTS=OFF",
        "-DZLIBNG_ENABLE_TESTS=OFF",
        "-DWITH_NATIVE_INSTRUCTIONS=OFF",
        "-DBUILD_SHARED_LIBS=OFF",
        cwd=build,
    )
    execute("cmake", "--build", build / "zlib-build", "--parallel", jobs, cwd=build)

    unpack(verified_input("sdl"), build / "sdl-source")
    triple = "i686-w64-mingw32" if arch == "x86" else "x86_64-w64-mingw32"
    mame.build_sdl(arch, jobs, f"/opt/llvm-runtime-xp/bin/{triple}-", RECIPE)
    outputs = [
        build / "zlib-build/libz.a",
        build / "sdl-install/lib/libSDL2.a",
        build / "sdl-install/lib/libSDL2main.a",
    ]
    return {"host_python": version, "archives": {f.name: sha256(f) for f in outputs}}


def dependencies(arch, jobs):
    """Build the C libraries used by the private interpreter with the SDK driver."""
    ROOT.mkdir(parents=True, exist_ok=True)
    for name in ("sqlite", "ffi", "openssl"):
        unzip(verified_input(name).name, ROOT / name)
    triple = "i686-w64-mingw32" if arch == "x86" else "x86_64-w64-mingw32"
    cc = triple + "-clang"
    environment = dict(
        os.environ,
        CC=cc,
        CXX=cc + "++",
        AR="llvm-ar",
        RANLIB="llvm-ranlib",
        NM="llvm-nm",
        STRIP="llvm-strip",
        CFLAGS="-O2 -g0",
        PKG_CONFIG_LIBDIR="/dev/null",
    )
    parallel = "-j" + str(jobs)
    if not (ROOT / "libsqlite3.a").exists():
        execute(cc, "-O2", "-c", "sqlite/sqlite3.c", "-o", "sqlite3.o")
        execute("llvm-ar", "rcsD", "libsqlite3.a", "sqlite3.o")
    ffi = ROOT / "ffi"
    if not (ffi / triple / "Makefile").exists():
        execute(
            "bash",
            "configure",
            "--build=x86_64-pc-linux-gnu",
            "--host=" + triple,
            "--enable-static",
            "--disable-shared",
            "--disable-docs",
            cwd=ffi,
            env=environment,
        )
    execute("make", parallel, cwd=ffi, env=environment)
    ssl = ROOT / "openssl"
    if not (ssl / "Makefile").exists():
        if arch == "x86":
            source = ssl / "crypto/thread/arch/thread_win.c"
            text = source.read_text()
            if "#include <emmintrin.h>" not in text:
                source.write_text("#include <emmintrin.h>\n" + text)
        execute(
            "perl",
            "Configure",
            "mingw" if arch == "x86" else "mingw64",
            "no-shared",
            "no-module",
            "no-async",
            "no-asm",
            "no-uplink",
            "no-tests",
            "no-apps",
            "no-docs",
            cwd=ssl,
            env=environment,
        )
    execute("make", parallel, "build_libs", cwd=ssl, env=environment)
    archives = [ffi / triple / ".libs/libffi.a", ROOT / "libsqlite3.a", ssl / "libssl.a", ssl / "libcrypto.a"]
    execute(
        cc,
        "-DFFI_STATIC_BUILD",
        "-I",
        ffi / triple / "include",
        "-Isqlite",
        "-Iopenssl/include",
        RECIPE / "compat/longreach_deps.c",
        *archives,
        "-lcrypt32",
        "-Wl,-Map=dependencies.map",
        "-o",
        "dependencies.exe",
    )
    entry = check_executable(ROOT / "dependencies.exe", arch)
    entry["crt_symbols"] = check_map(ROOT / "dependencies.map")
    return {"archives": {p.name: sha256(p) for p in archives}, "probe": entry}


def check_runtime_links(files, exports):
    """Match the actual DLL exports, including stdcall decorations, to staged consumers."""
    used = set()
    for path, entry in files.items():
        for library, names in entry["imports"].items():
            if library in exports:
                missing = set(names) - exports[library]
                if missing:
                    raise ValueError(f"{path}: {library} does not export {sorted(missing)}")
            if library == "retrolarium_yy.dll":
                used.update(names)
    if not used:
        raise ValueError("No YY imports in Windows runtime")
    return sorted(used)


def exported_symbols(abi):
    ordinals = set(abi.names.values()).union(abi.ordinal_only)
    return set(abi.names).union(f"#{number}" for number in ordinals)


def stage_runtime(arch, output):
    import runtime
    from check_yy_abi import read_exports

    source = output / "python-link"
    yy = output / "yy/retrolarium_yy.dll"
    ca = verified_input("ca")
    destination = output / "python"
    destination.mkdir()
    runtime.stage(destination, yy, binaries=source)
    if (destination / "Lib/tkinter").exists() or sha256(destination / "cacert.pem") != sha256(ca):
        raise ValueError("Unexpected Windows standard library or CA bundle")
    expected = {"python314.dll", "python3.dll", "python.exe", "pythonw.exe", yy.name, "DLLs/sqlite3.dll"}
    for module in (*runtime.STANDARD_EXTENSIONS, "_lzma", "_ctypes", "_sqlite3", "_ssl", "_hashlib"):
        expected.add(f"DLLs/{module}.pyd")
    files = {}
    exports = {}
    for path in destination.rglob("*"):
        if path.suffix.lower() not in {".exe", ".dll", ".pyd"}:
            continue
        name = path.relative_to(destination).as_posix()
        if name not in expected:
            raise ValueError(f"Unexpected Windows runtime file {name}")
        entry = check_executable(path, arch)
        if entry["sha256"] != sha256(yy if path.name == yy.name else source / path.name):
            raise ValueError("Runtime file changed during staging: " + name)
        files[name] = entry
        if path.suffix == ".dll":
            exports[path.name.lower()] = exported_symbols(read_exports(path))
    if files.keys() != expected:
        raise ValueError(f"Missing files in Windows runtime: {sorted(expected - files.keys())}")
    yy_imports = check_runtime_links(files, exports)
    return {
        "files": {name: details["sha256"] for name, details in sorted(files.items())},
        "yy_imports": yy_imports,
        "ca_sha256": sha256(ca),
        "yy_implementation_verified": True,
        "target_executed": False,
    }


def verify_mame(arch, output):
    binary = output / "mame/consoles.exe"
    result = check_executable(binary, arch)
    if arch == "x86" and "bcrypt.dll" in set(result["imports"]).union(result["additional_imports"]):
        raise ValueError("XP MAME must resolve bcrypt through YY")
    from check_yy_abi import read_exports

    exports = exported_symbols(read_exports(output / "yy/retrolarium_yy.dll"))
    result["yy_imports"] = check_runtime_links({"consoles.exe": result}, {"retrolarium_yy.dll": exports})
    result["crt_symbols"] = check_map(output / "mame.map")
    return result


def build_nsis(arch, jobs):
    import installer

    for key in ("nsis", "scons", "zlib"):
        verified_input(key)
    seven = installer.B / "7zip"
    seven.mkdir(exist_ok=True)
    execute("tar", "-xJf", verified_input("7zip"), "7zz", cwd=seven)
    installer.build(arch, jobs, longreach_crt=True)
    prefix = installer.B / "nsis-install"
    platform = "x86" if arch == "x86" else "amd64"
    stubs = {}
    for algorithm in ("zlib", "bzip2", "lzma"):
        for suffix in ("", "_solid"):
            name = f"{algorithm}{suffix}-{platform}-unicode"
            stubs[name] = check_executable(prefix / "share/nsis/Stubs" / name, arch, bootstrap=True)
    return {"stubs": stubs, "makensis_sha256": sha256(prefix / "bin/makensis"), "7zz_sha256": sha256(seven / "7zz")}


def package_windows(arch, image, commits, version, sdk, output, *, coordinated=False, public=False):
    import package
    import styled_installer
    import zipfile

    if set(commits) != {"studio", "core", "kit"} or any(not re.fullmatch("[a-f0-9]{40}", v) for v in commits.values()):
        raise ValueError("Expected three pinned build revisions")
    if not re.fullmatch("sha256:[a-f0-9]{64}", image or ""):
        raise ValueError("Missing package image ID")
    verified_input("certifi-license")
    sources = {name: {"commit": revision, "status": ""} for name, revision in commits.items()}
    core = Path("/source/retrolarium-core")
    sources["core"]["tracked_files"] = sorted(
        p.relative_to(core).as_posix() for p in (core / "python/retrolarium_core").rglob("*") if p.is_file()
    )
    provenance = {
        "images": {arch: image},
        "sources": sources,
        "version": version,
        "longreach_crt": sdk,
        "source_date_epoch": os.environ["SOURCE_DATE_EPOCH"],
        "release_qualified": public,
    }
    if public and not coordinated:
        raise ValueError("Public Windows packages require a coordinated SDK")
    if coordinated:
        import sys

        studio = RECIPE.parents[1]
        sys.path.insert(0, str(studio / "tools"))
        from build_targets import TARGETS, windows_target
        from release_matrix import sdk_revision, verify_windows_sdk

        target = windows_target(arch)
        verify_windows_sdk(target, image, sdk)
        if sha256(SDK / "LICENSE") != TARGETS[target]["crt_license_sha256"]:
            raise ValueError("Unexpected CRT license in SDK")
        for dep in ("core", "kit"):
            if (studio / ".github" / (dep + "-ref")).read_text().strip() != commits[dep]:
                raise ValueError("Worker source differs from Studio pin: " + dep)
        provenance["longreach"] = {"commit": sdk_revision(target, image)}
    app, inventory = package.stage(
        arch, provenance, out=output, kit_stage=output / "kit-stage", recipe=RECIPE, styled=True, longreach_crt=True
    )
    records = json.loads((output / "pe-inventory.json").read_text())
    for name in records:
        check_executable(app / name, arch)
    python = json.loads((output / "python-runtime.json").read_text())["artifacts"]["files"]
    mame = json.loads((output / "mame.json").read_text())["artifacts"]
    expected = {"python/" + name: digest for name, digest in python.items()}
    expected.update({"mame/retrolarium_yy.dll": python["retrolarium_yy.dll"], "mame/consoles.exe": mame["sha256"]})
    for name, digest in expected.items():
        if inventory.get(name) != digest:
            raise ValueError("Runtime payload changed: " + name)
    native = json.loads((output / "native/artifacts.json").read_text())
    check_executable(output / native["retrolarium-setup"]["path"], arch)
    archive, setup = styled_installer.build(arch, app, inventory, version, native, out=output, private_crt=False)
    check_executable(setup, arch, bootstrap=True)
    with zipfile.ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(app.name + "/" + name for name in inventory):
            raise ValueError("Portable archive inventory differs from setup")
        for name, digest in inventory.items():
            with z.open(app.name + "/" + name) as member:
                if hashlib.file_digest(member, "sha256").hexdigest() != digest:
                    raise ValueError("Portable archive payload changed: " + name)
    gui = native["retrolarium-gui-regression"]
    if check_executable(output / gui["path"], arch)["sha256"] != gui["sha256"]:
        raise ValueError("GUI driver changed")
    files = [archive, setup, output / "delivery/SHA256SUMS.txt"]
    return {
        "files": {path.name: sha256(path) for path in files},
        "gui_driver": gui,
        "payload_files": len(inventory),
        "pe_count": len(records),
        "release_qualified": public,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=("x86", "x64"), required=True)
    parser.add_argument("--jobs", type=int, default=3, choices=range(1, 33))
    parser.add_argument(
        "stage",
        choices=(
            "dependencies",
            "native",
            "assemblers",
            "prerequisites",
            "python-objects",
            "python-link",
            "python-extensions",
            "yy",
            "python-runtime",
            "nsis",
            "kit",
            "mame",
            "package",
        ),
    )
    parser.add_argument("--commits", type=json.loads)
    parser.add_argument("--builder-image")
    parser.add_argument("--coordinated", action="store_true")
    parser.add_argument("--public-release", action="store_true")
    parser.add_argument("--version", default="0.3.0-local")
    parser.add_argument("--crt-revision", required=True)
    args = parser.parse_args()
    if args.public_release and (not args.coordinated or not re.fullmatch(r"\d+\.\d+\.\d+(?:-rc\.\d+)?", args.version)):
        parser.error("Public packages require the coordinated recipe and an explicit release version")
    receipt = sdk_identity(args.arch)
    if args.coordinated:
        flags = json.loads((SDK / "libraries.json").read_text())["implementation_flags"]
        if "-std=c++23" not in flags:
            raise ValueError("Expected the C++23 implementation of Longreach CRT")
    if receipt["revision"] != args.crt_revision:
        raise ValueError("Unexpected CRT revision in SDK")
    output = Path("/out")
    output.mkdir(exist_ok=True)
    if args.stage == "dependencies":
        result = dependencies(args.arch, args.jobs)
    elif args.stage == "prerequisites":
        result = prerequisites(args.arch, args.jobs)
    elif args.stage == "python-objects":
        import longreach_python

        if not (output / "prerequisites.json").is_file():
            prerequisites(args.arch, args.jobs)
        result = longreach_python.build(args.arch, args.jobs)
    elif args.stage == "package":
        result = package_windows(
            args.arch,
            args.builder_image,
            args.commits or {},
            args.version,
            receipt,
            output,
            coordinated=args.coordinated,
            public=args.public_release,
        )
    elif args.stage == "mame":
        import mame
        from common import prepare_sources

        verified_input("mame")
        prepare_sources(json.loads((RECIPE / "inputs.lock.json").read_text()), ("mame",), longreach_crt=True)
        mame.build_consoles(args.arch, args.jobs, longreach_crt=True)
        result = verify_mame(args.arch, output)
    elif args.stage == "kit":
        import package

        if not re.fullmatch("sha256:[0-9a-f]{64}", args.builder_image or ""):
            raise ValueError("Kit packaging requires the builder image ID")
        result = package.stage_longreach_kit(args.arch, args.builder_image)
        result["manifest_sha256"] = sha256(output / "kit-stage/src/retrolarium_kit/core/toolchains/manifest.json")
    elif args.stage == "nsis":
        result = build_nsis(args.arch, args.jobs)
    elif args.stage == "python-runtime":
        result = stage_runtime(args.arch, output)
    elif args.stage == "yy":
        import longreach_yy

        result = longreach_yy.build(args.arch, output / "yy", verified_input, check_executable)
        result["crt_symbols"] = check_map(output / "yy/retrolarium_yy.map")
    elif args.stage == "python-extensions":
        import longreach_extensions

        result = longreach_extensions.build(
            args.arch, args.jobs, output / "python-link", ROOT, verified_input, check_executable
        )
    elif args.stage == "python-link":
        import longreach_python
        from longreach_link import yy_contract

        directory = output / "python-link"
        result = longreach_python.link(args.arch, verified_input("mingw5"), directory)
        files = {
            name: check_executable(directory / name, args.arch)
            for name in ("python314.dll", "python3.dll", "python.exe", "pythonw.exe")
        }
        core = files["python314.dll"]
        core["crt_symbols"] = check_map(directory / "python314.map")
        imports = set(core["imports"].get("retrolarium_yy.dll", []))
        _, exports = yy_contract(args.arch)
        if not imports or not imports <= exports:
            raise ValueError("Python does not match the YY-Thunks import contract")
        for exe in ("python.exe", "pythonw.exe"):
            if "Py_Main" not in files[exe]["imports"].get("python314.dll", []):
                raise ValueError(f"{exe} did not link the wide Python entry point")
        result["files"] = files
        result["yy_implementation_verified"] = False
    elif args.stage == "assemblers":
        import toolchains

        files = toolchains.build(args.arch, args.jobs, longreach_crt=True)["files"]
        result = {
            name: check_executable(output / "toolchains" / name, args.arch) for name in files if name.endswith(".exe")
        }
    else:
        import native

        artifacts = native.build(args.arch, args.jobs, version=args.version, longreach_crt=True)
        result = {name: check_executable(output / record["path"], args.arch) for name, record in artifacts.items()}
        for name in ("retrolarium-studio", "retrolarium-setup"):
            result[name]["crt_symbols"] = check_map(output / "native" / (name + ".map"))
    (output / (args.stage + ".json")).write_text(json.dumps({"sdk": receipt, "artifacts": result}, indent=2) + "\n")


if __name__ == "__main__":
    main()
