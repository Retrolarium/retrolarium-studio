"""Assemble an architecture-only local Windows package from build outputs."""

import json
import shutil
import sys
import zipfile
from pathlib import Path
from common import sha256
from msvc import run
from pe import inspect

HOSTS = {"x86": "windows-x86", "x64": "windows-x86_64"}
NATIVE = ["retrolarium-studio", "retrolarium-flicky-level-writer", "retrolarium-ymfm-renderer", "rlcore"]


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def stage(
    arch,
    provenance,
    *,
    out=Path("/out"),
    sources=Path("/source"),
    kit_stage=Path("/kit-stage"),
    build_root=Path("/build"),
    recipe=Path("/recipe"),
    inputs=Path("/inputs"),
    styled=False,
):
    out = Path(out)
    root = out / "package"
    app = root / "RetrolariumStudio"
    # Replacing a generated package is confined to this owned staging directory.
    # Builds must not target an installation directory.
    if root.exists():
        if not (root / ".retrolarium-staging").exists():
            raise ValueError("Refusing to replace unmarked package directory")
        shutil.rmtree(root)
    root.mkdir()
    (root / ".retrolarium-staging").write_text("Windows LLVM staging\n")
    app.mkdir()
    native = json.loads((out / "native/artifacts.json").read_text())
    for name in NATIVE:
        item = native[name]
        source = out / item["path"]
        if sha256(source) != item["sha256"]:
            raise ValueError("Native artifact changed: " + name)
        copy(source, app / (name + ".exe" if name == "retrolarium-studio" else "tools/" + name + ".exe"))
    shutil.copytree(out / "python", app / "python")
    shutil.copytree(out / "mame", app / "mame")
    copy(out / "runtime/retrolarium_yy.dll", app / "mame/retrolarium_yy.dll")
    kit = sources / "retrolarium-kit"
    core = sources / "retrolarium-core"
    studio = sources / "retrolarium-studio"
    shutil.copytree(kit_stage / "src/retrolarium_kit", app / "kit/retrolarium_kit")
    names = [
        name
        for name in provenance["sources"]["core"]["tracked_files"]
        if Path(name).is_relative_to("python/retrolarium_core")
    ]
    for name in filter(None, names):
        copy(core / name, app / "kit" / Path(name).relative_to("python"))
    copy(out / native["rlcore"]["path"], app / "kit/retrolarium_core/_core" / HOSTS[arch] / "rlcore.exe")
    sys.path.insert(0, str(studio / "tools"))
    from package_bootstrap import write_kit_entrypoint

    write_kit_entrypoint(app / "kit")
    qualified = provenance.get("release_qualified") is True
    if qualified:
        from release_matrix import public_build_qualification

        if not styled:
            raise ValueError("Public LLVM packages require the styled installer")
        public_build_qualification("windows-" + arch, provenance["images"][arch], provenance["sources"])
    tools = app / "kit/retrolarium_kit/core/toolchains"
    manifest = json.loads((tools / "manifest.json").read_text())
    rebuilt = json.loads((out / "toolchains/build.json").read_text())
    for component in manifest["components"].values():
        host = component["hosts"][HOSTS[arch]]
        crt_rel = (
            "payloads/" + HOSTS[arch] + "/" + next(iter(host["commands"].values())).split("/")[0] + "/msvcr100.dll"
        )
        if not any(record["package_path"] == crt_rel for record in host["files"]):
            host["files"].append(
                {
                    "package_path": crt_rel,
                    "install_path": Path(crt_rel).relative_to(Path("payloads") / HOSTS[arch]).as_posix(),
                    "executable": False,
                }
            )
        for record in host["files"]:
            rel = Path(record["package_path"])
            parts = rel.parts
            if parts[:2] != ("payloads", HOSTS[arch]):
                continue
            source = out / "toolchains" / Path(*parts[2:])
            if rel.name.lower() == "msvcr100.dll":
                source = out / "crt/msvcr100.dll"
            if not source.is_file():
                raise ValueError("Missing rebuilt assembler payload: " + str(rel))
            copy(source, tools / rel)
            record.update(size=source.stat().st_size, sha256=sha256(source))
        if "corresponding_sources" in component:
            source = rebuilt["asl_source"]
            component["corresponding_sources"] = {HOSTS[arch]: source}
            # Ship exactly the corresponding archive for the rebuilt ASL variant.
            sources = tools / "sources"
            if sources.exists():
                shutil.rmtree(sources)
            copy(kit / "src/retrolarium_kit/core/toolchains" / source["package_path"], tools / source["package_path"])
    manifest["host_build_environments"] = {
        HOSTS[arch]: {
            "compiler": "LLVM 21.1.8",
            "builder_image": provenance["images"][arch],
            "recipe": "tools/build-windows.py",
            "source_commits": rebuilt["source_commits"],
        }
    }
    # Every assembler and adjacent CRT is described by the rebuilt manifest.
    (tools / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    sys.path.insert(0, str(kit / "tools"))
    from package_kit import validate_staged_host

    validate_staged_host(tools, HOSTS[arch])
    copy(studio / "LICENSE", app / "LICENSE.txt")
    copy(studio / "THIRD-PARTY.md", app / "THIRD-PARTY.txt")
    shutil.copytree(studio / "resources/licenses", app / "licenses")
    copy(recipe / "YY-Thunks-LICENSE.txt", app / "licenses/YY-Thunks-LICENSE.txt")
    copy(out / "crt/EULA.rtf", app / "licenses/Microsoft-VC2010-EULA.rtf")
    copy(inputs / "certifi-LICENSE.txt", app / "licenses/certifi-LICENSE.txt")
    source_licenses = {
        "python": ["LICENSE"],
        "openssl": ["LICENSE.txt"],
        "ffi": ["LICENSE"],
        "bzip2-1.0.8": ["LICENSE"],
        "xz-5.2.5": ["COPYING", "COPYING.LGPLv2.1", "COPYING.GPLv2", "COPYING.GPLv3"],
        "sdl-source": ["LICENSE.txt"],
        "zlib": ["LICENSE.md"],
        "zstd-1.5.7": ["LICENSE"],
        "mpdecimal-4.0.0": ["COPYRIGHT.txt"],
    }
    for source, files in source_licenses.items():
        found = [build_root / source / name for name in files if (build_root / source / name).is_file()]
        if not found:
            raise ValueError("Missing source notice: " + source)
        for path in found:
            copy(path, app / "licenses/runtime" / source / path.name)
    sqlite_notice = (
        (build_root / "sqlite-3.50.4.0/sqlite3.h")
        .read_text()
        .split("*************************************************************************", 1)[0]
    )
    (app / "licenses/runtime/SQLite-public-domain.txt").write_text(sqlite_notice.rstrip() + "\n*/\n")
    copy(build_root / "nsis/COPYING", app / "licenses/NSIS-COPYING.txt")
    # Native Qt/library attribution comes from checked-in notices. The image ID
    # differs from the official release inventory: retain that distinction.
    info = dict(
        provenance,
        base_commits={name: record["commit"] for name, record in provenance["sources"].items()},
        source_changes={name: record["status"] for name, record in provenance["sources"].items()},
        qt_sdk_image=provenance["images"][arch],
        architecture=arch,
        host=HOSTS[arch],
        local_only=not qualified,
        release_qualified=qualified,
        qualification_pending=[]
        if qualified
        else ["LLVM SDK attribution/relinking review", "public release acceptance"],
        compiler="LLVM 21.1.8",
        minimum_windows="XP SP3" if arch == "x86" else "7 SP1",
        components={"python": "3.14.6", "openssl": "3.5.7", "mame": "0.289", "sdl": "2.32.10"},
        assembler_build=rebuilt,
        security_tests_local=False,
    )
    (app / "BUILD-INFO.json").write_text(json.dumps(info, indent=2) + "\n")
    (app / "BUILD-INFO.txt").write_text(
        info["version"]
        + "\n"
        + "\n".join(name + ": " + record["commit"] for name, record in provenance["sources"].items())
        + "\nLLVM SDK: "
        + provenance["images"][arch]
        + "\nLocal acceptance package; public-release qualification pending.\n"
    )
    (app / "README.txt").write_text(
        "Retrolarium Studio - local Windows LLVM acceptance build\nArchitecture: "
        + arch
        + "\nMinimum Windows: "
        + info["minimum_windows"]
        + "\nNo ROMs or test reports are bundled.\nThis package is not qualified for public release; see BUILD-INFO.json.\n"
    )
    if qualified:
        urls = "\n".join(
            "https://github.com/Retrolarium/retrolarium-" + name + "/tree/" + item["commit"]
            for name, item in provenance["sources"].items()
        )
        qt_source = json.loads((studio / "resources/licenses/qt-3rdparty/manifest.json").read_text())["source"]
        (app / "README.txt").write_text(
            "Retrolarium Studio "
            + info["version"]
            + "\nWindows "
            + arch
            + "; minimum "
            + info["minimum_windows"]
            + "\nBring your own ROMs.\n\nCorresponding application sources:\n"
            + urls
            + "\nSDK build recipe: https://github.com/OpenKaryon/longreach-qt/tree/"
            + provenance["longreach"]["commit"]
            + "\nQt source: "
            + qt_source["url"]
            + "\nQt source SHA-256: "
            + qt_source["sha256"]
            + "\nBuild with tools/build-windows.py --styled-installer --public-release and this version.\n"
            + "See BUILD-INFO.json, THIRD-PARTY.txt and licenses/ for exact inputs and notices.\n",
            encoding="utf-8",
        )
    records = {}
    for p in list(app.rglob("*")):
        if p.suffix.lower() not in {".exe", ".dll", ".pyd"}:
            continue
        entry = inspect(p)
        if entry["bits"] != (32 if arch == "x86" else 64):
            raise ValueError("Foreign PE architecture: " + str(p))
        if "msvcr100.dll" in entry["imports"] and not (p.parent / "msvcr100.dll").exists():
            copy(out / "crt/msvcr100.dll", p.parent / "msvcr100.dll")
    for p in app.rglob("*"):
        if p.suffix.lower() in {".exe", ".dll", ".pyd"}:
            entry = inspect(p)
            bad = [
                n for n in entry["imports"] if n.startswith(("api-ms-", "ext-ms-", "vcruntime")) or n == "ucrtbase.dll"
            ]
            if bad:
                raise ValueError("Unresolved modern runtime imports: " + str(p) + ": " + str(bad))
            records[p.relative_to(app).as_posix()] = entry
    (out / "pe-inventory.json").write_text(json.dumps(records, indent=2) + "\n")
    if styled:
        from styled_installer import stage_runtime

        stage_runtime(app, out / "crt/msvcr100.dll", arch)
    inventory = {p.relative_to(app).as_posix(): sha256(p) for p in sorted(app.rglob("*")) if p.is_file()}
    (out / "package-inventory.json").write_text(json.dumps(inventory, indent=2) + "\n")
    return app, inventory


def nsis_escape(value):
    return value.replace("$", "$$").replace('"', '$\\"')


def installer(arch, app, inventory, version):
    out = Path("/out")
    delivery = out / "delivery"
    delivery.mkdir(exist_ok=True)
    filename = "RetrolariumStudio-" + version + "-windows-" + arch
    archive = delivery / (filename + ".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel in sorted(inventory):
            data = (app / rel).read_bytes()
            entry = zipfile.ZipInfo("RetrolariumStudio/" + rel, (2000, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, data)
    exe = delivery / (filename + "-setup.exe")
    identity = "RetrolariumStudioLocalLLVM" + arch
    lines = [
        "Unicode true",
        "Target " + ("x86-unicode" if arch == "x86" else "amd64-unicode"),
        "RequestExecutionLevel user",
        "SetCompressor /SOLID lzma",
        'Name "Retrolarium Studio ' + nsis_escape(version) + " (" + arch + ')"',
        'OutFile "' + str(exe) + '"',
        'InstallDir "$LOCALAPPDATA\\Retrolarium Studio Local LLVM ' + arch + '"',
        'LicenseData "' + str(app / "LICENSE.txt") + '"',
        "Page license",
        "Page directory",
        "Page instfiles",
        "UninstPage uninstConfirm",
        "UninstPage instfiles",
        'Section "Retrolarium Studio"',
        "SetShellVarContext current",
        'IfFileExists "$INSTDIR\\retrolarium-local-llvm.marker" directory_ok',
        'IfFileExists "$INSTDIR\\*.*" directory_not_empty directory_ok',
        "directory_not_empty:",
        'MessageBox MB_OK|MB_ICONSTOP "Choose an empty directory or this local LLVM installation." /SD IDOK',
        "SetErrorLevel 3",
        "Abort",
        "directory_ok:",
    ]
    gate = "AtLeastWinXP" if arch == "x86" else "AtLeastWin7"
    service_pack = "3" if arch == "x86" else "1"
    exact = "IsWinXP" if arch == "x86" else "IsWin7"
    lines[0:0] = ['!include "LogicLib.nsh"', '!include "WinVer.nsh"']
    init = [
        "Function .onInit",
        "${IfNot} ${" + gate + "}",
        'MessageBox MB_OK|MB_ICONSTOP "This Windows version is not supported." /SD IDOK',
        "SetErrorLevel 2",
        "Abort",
        "${EndIf}",
        "${If} ${" + exact + "}",
        "${AndIfNot} ${AtLeastServicePack} " + service_pack,
        'MessageBox MB_OK|MB_ICONSTOP "Install the required Windows service pack first." /SD IDOK',
        "SetErrorLevel 2",
        "Abort",
        "${EndIf}",
        "FunctionEnd",
    ]
    lines[lines.index('Section "Retrolarium Studio"') : lines.index('Section "Retrolarium Studio"')] = init
    # Enumerate files explicitly; no private data can enter via File /r.
    for rel in sorted(inventory):
        path = Path(rel)
        lines += [
            'SetOutPath "$INSTDIR\\' + nsis_escape(path.parent.as_posix().replace("/", "\\")) + '"',
            'File "' + nsis_escape(str(app / rel)) + '"',
        ]
    lines += [
        'FileOpen $0 "$INSTDIR\\retrolarium-local-llvm.marker" w',
        'FileWrite $0 "Retrolarium local LLVM ' + arch + '"',
        "FileClose $0",
        'WriteUninstaller "$INSTDIR\\Uninstall.exe"',
        'CreateDirectory "$SMPROGRAMS\\Retrolarium Studio Local LLVM ' + arch + '"',
        'CreateShortCut "$SMPROGRAMS\\Retrolarium Studio Local LLVM '
        + arch
        + '\\Retrolarium Studio.lnk" "$INSTDIR\\retrolarium-studio.exe"',
        'WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\'
        + identity
        + '" "DisplayName" "Retrolarium Studio Local LLVM '
        + arch
        + '"',
        'WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\'
        + identity
        + '" "UninstallString" "$\\"$INSTDIR\\Uninstall.exe$\\""',
        "SectionEnd",
        'Section "Uninstall"',
        "SetShellVarContext current",
    ]
    for rel in sorted(inventory, reverse=True):
        lines += ['Delete "$INSTDIR\\' + nsis_escape(rel.replace("/", "\\")) + '"']
    lines += ['Delete "$INSTDIR\\retrolarium-local-llvm.marker"', 'Delete "$INSTDIR\\Uninstall.exe"']
    # Normal launches can cache shipped Python modules. These names are owned
    # by the corresponding shipped module; unrelated user files remain intact.
    cache_dirs = set()
    for relative in inventory:
        path = Path(relative)
        if path.suffix != ".py":
            continue
        cache = path.parent / "__pycache__"
        cache_dirs.add(cache)
        for optimization in ["", ".opt-1", ".opt-2"]:
            name = cache / (path.stem + ".cpython-314" + optimization + ".pyc")
            lines.append('Delete "$INSTDIR\\' + nsis_escape(name.as_posix().replace("/", "\\")) + '"')
    for cache in sorted(cache_dirs, key=lambda p: len(p.parts), reverse=True):
        lines.append('RMDir "$INSTDIR\\' + nsis_escape(cache.as_posix().replace("/", "\\")) + '"')
    for path in sorted([p for p in app.rglob("*") if p.is_dir()], key=lambda p: len(p.parts), reverse=True):
        lines += ['RMDir "$INSTDIR\\' + nsis_escape(path.relative_to(app).as_posix().replace("/", "\\")) + '"']
    lines += [
        'RMDir "$INSTDIR"',
        'Delete "$SMPROGRAMS\\Retrolarium Studio Local LLVM ' + arch + '\\Retrolarium Studio.lnk"',
        'RMDir "$SMPROGRAMS\\Retrolarium Studio Local LLVM ' + arch + '"',
        'DeleteRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\' + identity + '"',
        "SectionEnd",
        "",
    ]
    script = out / "installer.nsi"
    script.write_text("\n".join(lines))
    run("/build/nsis-install/bin/makensis", "-V2", script)
    if inspect(exe)["bits"] != (32 if arch == "x86" else 64):
        raise ValueError("Installer bitness mismatch")
    sums = "".join(sha256(path) + "  " + path.name + "\n" for path in [archive, exe])
    (delivery / "SHA256SUMS.txt").write_text(sums)
    return [archive, exe]
