"""Package the styled Qt installer without executing target Windows binaries."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib

ASSEMBLY = "Retrolarium.Setup.CRT"


def stage_runtime(app: Path, crt: Path, arch: str) -> None:
    destination = app / ASSEMBLY
    destination.mkdir()
    shutil.copyfile(crt, destination / "msvcr100.dll")
    machine = "x86" if arch == "x86" else "amd64"
    (destination / (ASSEMBLY + ".manifest")).write_text(
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">\n'
        f'  <assemblyIdentity type="win32" name="{ASSEMBLY}" version="1.0.0.0" processorArchitecture="{machine}"/>\n'
        '  <file name="msvcr100.dll"/>\n</assembly>\n',
        encoding="utf-8",
    )


def create_worker(stub: Path, app: Path, inventory: dict[str, str], output: Path, version: str) -> None:
    """Write InstallerPackage v1 (including Qt's four-byte qCompress prefix)."""
    if "retrolarium-studio.exe" not in inventory:
        raise ValueError("The payload has no Studio executable")
    records = []
    with output.open("xb") as stream:
        data = stub.read_bytes()
        stream.write(data)
        stub_size = len(data)
        for relative, expected in sorted(inventory.items()):
            path = Path(relative)
            if path.is_absolute() or ".." in path.parts or path.as_posix() != relative:
                raise ValueError("Invalid payload path: " + relative)
            data = (app / path).read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != expected:
                raise ValueError("Payload changed: " + relative)
            packed = struct.pack(">I", len(data)) + zlib.compress(data, 9)
            records.append(
                dict(path=relative, offset=stream.tell(), size=len(data), packedSize=len(packed), sha256=digest)
            )
            stream.write(packed)
        manifest = json.dumps(
            dict(format=1, version=version, stubSize=stub_size, files=records),
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        offset = stream.tell()
        stream.write(manifest)
        stream.write(b"RETROLARIUM-PKG1" + struct.pack("<QQ", offset, len(manifest)))


def build(
    arch: str,
    app: Path,
    inventory: dict[str, str],
    version: str,
    native: dict,
    *,
    out: Path = Path("/out"),
    source: Path = Path("/source/retrolarium-studio"),
    private_crt: bool = True,
) -> list[Path]:
    from common import sha256
    from msvc import run
    from pe import inspect

    sys.path.insert(0, str(source / "tools"))
    from check_setup_binary import check
    from release import read_setup_payload

    delivery = out / "delivery"
    delivery.mkdir(exist_ok=True)
    from build_targets import windows_target

    name = f"RetrolariumStudio-{version}-{windows_target(arch)}"
    staging = Path(tempfile.mkdtemp(prefix="styled-installer-", dir=out))
    stub = out / native["retrolarium-setup"]["path"]
    if sha256(stub) != native["retrolarium-setup"]["sha256"]:
        raise ValueError("Installer worker changed after build")
    check(stub)
    worker = staging / "setup.exe"
    create_worker(stub, app, inventory, worker, version)
    # The existing independent reader verifies every compressed payload hash.
    parsed_version, parsed = read_setup_payload(worker)
    if parsed_version != version or parsed != inventory:
        raise ValueError("The styled installer differs from the portable package")
    archive = delivery / (name + ".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for relative in sorted(inventory):
            entry = zipfile.ZipInfo("RetrolariumStudio/" + relative, (2000, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, (app / relative).read_bytes())
    executable = delivery / (name + "-setup.exe")
    from package import nsis_escape

    def quoted(path):
        return '"' + nsis_escape(str(path)) + '"'

    runtime_commands = []
    runtime_files = []
    if private_crt:
        runtime_files = [app / ASSEMBLY / "msvcr100.dll", app / ASSEMBLY / (ASSEMBLY + ".manifest")]
        runtime_commands = [
            'SetOutPath "$PLUGINSDIR\\' + ASSEMBLY + '"',
            *["File " + quoted(path) for path in runtime_files],
        ]
    script = staging / "bootstrap.nsi"
    script.write_text(
        "\n".join(
            [
                '!include "FileFunc.nsh"',
                "!insertmacro GetParameters",
                "!insertmacro GetOptions",
                '!include "LogicLib.nsh"',
                '!include "WinVer.nsh"',
                "Unicode true",
                "Target " + ("x86-unicode" if arch == "x86" else "amd64-unicode"),
                "RequestExecutionLevel user",
                "SilentInstall silent",
                "AutoCloseWindow true",
                # Worker data is already compressed per file. A solid outer
                # archive writes an additional temporary stream before Qt opens.
                "SetCompressor lzma",
                "SetCompress off",
                'Name "Retrolarium Studio Setup"',
                "OutFile " + quoted(executable),
                "Var Arguments",
                "Function .onInit",
                "${GetParameters} $Arguments",
                "ClearErrors",
                '${GetOptions} $Arguments "--silent" $0',
                "IfErrors interactive",
                "StrCpy $1 1",
                "interactive:",
                "${IfNot} ${" + ("AtLeastWinXP" if arch == "x86" else "AtLeastWin7") + "}",
                "StrCmp $1 1 +2",
                'MessageBox MB_OK|MB_ICONSTOP "This Windows version is not supported."',
                "SetErrorLevel 2",
                "Abort",
                "${EndIf}",
                "${If} ${" + ("IsWinXP" if arch == "x86" else "IsWin7") + "}",
                "${AndIfNot} ${AtLeastServicePack} " + ("3" if arch == "x86" else "1"),
                "StrCmp $1 1 +2",
                'MessageBox MB_OK|MB_ICONSTOP "Install the required Windows service pack first."',
                "SetErrorLevel 2",
                "Abort",
                "${EndIf}",
                "FunctionEnd",
                "Section",
                "InitPluginsDir",
                'SetOutPath "$PLUGINSDIR"',
                "File " + quoted(worker),
                *runtime_commands,
                "${GetParameters} $Arguments",
                "ExecWait '\"$PLUGINSDIR\\setup.exe\" $Arguments' $0",
                "SetErrorLevel $0",
                "SectionEnd",
                "",
            ]
        ),
        encoding="utf-8",
    )
    run("/build/nsis-install/bin/makensis", "-V2", script)
    check(executable)
    entry = inspect(executable)
    if entry["bits"] != (32 if arch == "x86" else 64):
        raise ValueError("Bootstrap architecture mismatch")
    if any(n.lower().startswith(("msvcr", "vcruntime", "ucrtbase", "api-ms-", "ext-ms-")) for n in entry["imports"]):
        raise ValueError("The bootstrap must not require a separate CRT")
    extracted = staging / "bootstrap-extracted"
    # The LLVM stub also contains the NSIS signature as data, which can
    # confuse automatic format detection. Require the NSIS reader.
    run("/build/7zip/7zz", "x", "-tnsis", executable, "-o" + str(extracted), "-y", "-bso0")
    expected = {"$PLUGINSDIR/setup.exe": sha256(worker)}
    expected.update({"$PLUGINSDIR/" + ASSEMBLY + "/" + path.name: sha256(path) for path in runtime_files})
    actual = {p.relative_to(extracted).as_posix(): sha256(p) for p in extracted.rglob("*") if p.is_file()}
    if actual != expected:
        raise ValueError("The bootstrap has an unexpected or changed payload")
    (delivery / "SHA256SUMS.txt").write_text("".join(sha256(p) + "  " + p.name + "\n" for p in (archive, executable)))
    (staging / "verification.json").write_text(
        json.dumps(
            {
                "payload_equal": True,
                "payload_files": len(inventory),
                "worker_sha256": sha256(worker),
                "bootstrap_sha256": sha256(executable),
                "bootstrap_pe": entry,
                "target_binaries_executed_during_build": False,
            },
            indent=2,
        )
        + "\n"
    )
    return [archive, executable]
