"""Record native build provenance, zip the package and generate release notes from packaged files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import zipfile
import zlib

STUDIO = Path(__file__).resolve().parents[1]
# The setup program's payload (installer/src/installer_package.cpp): the
# installer, the zlib-compressed files (qCompress: a big-endian size, then a
# zlib stream), a JSON manifest and a footer that locates the manifest.
PAYLOAD_MAGIC = b"RETROLARIUM-PKG1"
PAYLOAD_FOOTER = 32
PAYLOAD_FORMAT = 1
# One fixed time for every ZIP entry: the same package gives the same ZIP.
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
NATIVE_FILES = (
    "retrolarium-studio.exe",
    "retrolarium-setup.exe",
    "tools/retrolarium-flicky-level-writer.exe",
    "tools/retrolarium-ymfm-renderer.exe",
    "tools/rlcore.exe",
)
REQUIRED_LICENSES = (
    "LICENSE.txt",
    "python/LICENSE.txt",
    "mame/COPYING",
    "licenses/Qt-LGPL-3.0.txt",
    "licenses/OFL-Barlow.txt",
    "licenses/OFL-IBMPlex.txt",
    "licenses/mingw-w64-runtime.txt",
    "licenses/ymfm-BSD-3-Clause.txt",
    "kit/retrolarium_kit/core/toolchains/licenses/AS-GPL-2.0.txt",
    "kit/retrolarium_kit/core/toolchains/licenses/cc65-Zlib.txt",
    "kit/retrolarium_kit/core/toolchains/licenses/p2bin-ISC.txt",
    "kit/retrolarium_kit/core/opendisksys/LICENSE-LGPL-3.0.txt",
)


def git(root: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(root), *args],
        env={
            **{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
            "GIT_OPTIONAL_LOCKS": "0",
        },
        check=True,
        capture_output=True,
    ).stdout


def sources() -> dict:
    result = {}
    for name, root in (("Studio", STUDIO), ("Core", STUDIO.parent / "retrolarium-core")):
        diff = git(root, "diff", "--binary", "HEAD")
        untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z")
        changes = hashlib.sha256(diff)
        for entry in untracked.split(b"\0"):
            if entry:
                changes.update(entry)
                changes.update((root / os.fsdecode(entry)).read_bytes())
        result[name] = {
            "commit": git(root, "rev-parse", "HEAD").decode().strip(),
            "changes": changes.hexdigest() if diff or untracked else None,
        }
    return result


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_core_ref(allow_mismatch: bool = False) -> None:
    expected = (STUDIO / ".github/core-ref").read_text(encoding="utf-8").strip()
    actual = git(STUDIO.parent / "retrolarium-core", "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError(".github/core-ref must pin a full Core commit")
    if actual != expected and not allow_mismatch:
        raise ValueError(
            "Core HEAD differs from .github/core-ref; use the coordinated Core, or "
            "-AllowCoreMismatch for development only"
        )


def verify_kit_ref(allow_mismatch: bool = False) -> str:
    expected = (STUDIO / ".github/kit-ref").read_text(encoding="utf-8").strip()
    actual = git(STUDIO.parent / "retrolarium-kit", "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError(".github/kit-ref must pin a full Kit commit")
    if actual != expected and not allow_mismatch:
        raise ValueError(
            "Kit HEAD differs from .github/kit-ref; use the coordinated Kit, or -AllowKitMismatch for development only"
        )
    return actual


def qt_notices() -> dict:
    return json.loads((STUDIO / "resources/licenses/qt-3rdparty/manifest.json").read_text(encoding="utf-8"))


def require_release_qualified(info: object) -> None:
    """An acceptance marker is a publication refusal, regardless of packaging format."""
    if not isinstance(info, dict):
        raise ValueError("BUILD-INFO.json must contain an object")
    for key in ("release_qualified", "public_release_qualified"):
        if key in info and not isinstance(info[key], bool):
            raise ValueError(f"BUILD-INFO.json {key} must be a boolean")
        if info.get(key) is False:
            raise ValueError("local acceptance package; not qualified for public release")
    if info.get("local_only") or info.get("qualification_pending"):
        raise ValueError("local acceptance package; not qualified for public release")


def verify_archive_qualification(bundle: zipfile.ZipFile, prefix: str) -> None:
    try:
        raw = bundle.read(prefix + "BUILD-INFO.json")
    except KeyError:
        return  # Historical packages use the existing native-build.json contract.
    require_release_qualified(json.loads(raw))


def package_notices(package: Path, version: str) -> None:
    """Copy every reviewed runtime notice and write a user-facing source map."""
    manifest = qt_notices()
    folder = package / "licenses/qt-3rdparty"
    folder.mkdir(parents=True, exist_ok=True)
    for component in manifest["components"]:
        source = STUDIO / "resources/licenses/qt-3rdparty" / component["notice"]
        if digest(source) != component["sha256"]:
            raise ValueError(f"Qt license text differs from its reviewed manifest: {source.name}")
        shutil.copy2(source, folder / source.name)
    write(folder / "manifest.json", manifest)
    shutil.copy2(STUDIO / "THIRD-PARTY.md", package / "THIRD-PARTY.txt")
    for name in REQUIRED_LICENSES:
        if not (package / name).is_file() or not (package / name).stat().st_size:
            raise ValueError(f"required license is missing: {name}")
    record = json.loads((package / "native-build.json").read_text(encoding="utf-8"))
    if record.get("qt_image") != manifest["reviewed_sdk_image"]:
        raise ValueError("Qt SDK differs from the reviewed attribution inventory; review its sources before packaging")
    info = (package / "BUILD-INFO.txt").read_text(encoding="utf-8-sig")
    kit = re.search(r"^Kit:\s*([0-9a-f]{40})\s*$", info, re.M)
    if kit is None:
        raise ValueError("BUILD-INFO.txt must name the exact Kit commit")
    urls = {
        name.lower() + "_url": "https://github.com/Retrolarium/retrolarium-"
        + name.lower()
        + "/tree/"
        + record["sources"][name]["commit"]
        for name in ("Studio", "Core")
    }
    urls["kit_url"] = "https://github.com/Retrolarium/retrolarium-kit/tree/" + kit.group(1)
    urls["studio_file_url"] = urls["studio_url"].replace("/tree/", "/blob/")
    urls["kit_file_url"] = urls["kit_url"].replace("/tree/", "/blob/")
    bios = json.loads((package / "kit/retrolarium_kit/core/opendisksys/manifest.json").read_text(encoding="utf-8"))
    python = record["package"]["python"]["version"]
    text = (
        (STUDIO / "packaging/README.txt.in")
        .read_text(encoding="utf-8")
        .format(
            version=version,
            **urls,
            qt_version=manifest["qt_version"],
            qt_source_url=manifest["source"]["url"],
            qt_source_sha256=manifest["source"]["sha256"],
            longreach_url="https://github.com/OpenKaryon/longreach-qt/tree/" + manifest["longreach_commit"],
            mame_url="https://github.com/mamedev/mame/tree/" + record["package"]["mame"]["commit"],
            python_version=python,
            python_url="https://github.com/python/cpython/tree/v" + python,
            bios_url=bios["source"].removesuffix(".git").rstrip("/") + "/tree/" + bios["commit"],
        )
    )
    (package / "README.txt").write_text(text, encoding="utf-8")


def verify_package_notices(bundle: zipfile.ZipFile, prefix: str, version: str) -> None:
    verify_archive_qualification(bundle, prefix)
    try:
        text = bundle.read(prefix + "README.txt").decode("utf-8-sig")
        if not text.splitlines() or text.splitlines()[0] != f"Retrolarium Studio {version}":
            raise ValueError("README.txt has a different package version")
        for url in (
            "https://github.com/Retrolarium/retrolarium-studio/tree/",
            "https://github.com/Retrolarium/retrolarium-kit/tree/",
            "https://github.com/Retrolarium/retrolarium-core/tree/",
            "https://github.com/OpenKaryon/longreach-qt/tree/",
            "https://github.com/mamedev/mame/tree/",
        ):
            if not re.search(re.escape(url) + r"[0-9a-f]{40}", text):
                raise ValueError(f"README.txt has no exact corresponding source: {url}")
        manifest = qt_notices()
        record = json.loads(bundle.read(prefix + "native-build.json"))
        if record.get("qt_image") != manifest["reviewed_sdk_image"]:
            raise ValueError("Qt SDK differs from the reviewed attribution inventory")
        for component in manifest["components"]:
            name = "licenses/qt-3rdparty/" + component["notice"]
            if hashlib.sha256(bundle.read(prefix + name)).hexdigest() != component["sha256"]:
                raise ValueError(f"release contains a changed Qt notice: {name}")
        for name in (*REQUIRED_LICENSES, "THIRD-PARTY.txt"):
            if not bundle.read(prefix + name).strip():
                raise ValueError(f"required license is empty: {name}")
    except KeyError as error:
        raise ValueError(f"release is missing a required README or license: {error}") from error


def write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def record_build(bin_dir: Path, source_record: Path, qt_image: str | None = None) -> None:
    state = json.loads(source_record.read_text(encoding="utf-8"))
    if state != sources():
        raise ValueError("Studio or Core changed during the native build; rebuild before packaging")
    files = {name: digest(bin_dir / name) for name in NATIVE_FILES}
    record = {"schema_version": 1, "sources": state, "files": files}
    if qt_image:
        # The Qt SDK image the build ran in (its image ID: a local build has
        # no registry digest).
        record["qt_image"] = qt_image
    write(bin_dir / "native-build.json", record)


def mame_commit() -> str:
    """The MAME commit the package ships: tools/mame/COMMIT, which the MAME builds read too."""
    commit = (STUDIO / "tools/mame/COMMIT").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError(f"tools/mame/COMMIT does not hold a commit: {commit!r}")
    return commit


def record_package(package: Path, python_version: str) -> None:
    """Adds what the package carries besides the native build to its copy of
    native-build.json: the private Python's version and hashes, and MAME's
    commit and hash."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.\d+\S*", python_version)
    if not match:
        raise ValueError(f"not a Python version: {python_version!r}")
    runtime = package / "python"
    dll = f"python{match.group(1)}{match.group(2)}.dll"
    if not (runtime / "python.exe").is_file() or not (runtime / dll).is_file():
        raise ValueError(f"the package's Python has no python.exe or {dll} for Python {python_version}")
    python_files = {
        f"python/{path.name}": digest(path)
        for path in sorted([*runtime.glob("python*.exe"), *runtime.glob("python3*.dll")])
    }
    mame = package / "mame/consoles.exe"
    if not mame.is_file():
        raise ValueError("the package has no mame/consoles.exe")
    record_path = package / "native-build.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["package"] = {
        "python": {"version": python_version, "files": python_files},
        "mame": {"commit": mame_commit(), "files": {"mame/consoles.exe": digest(mame)}},
    }
    write(record_path, record)


def private_game_data(name: str, data: bytes | None = None) -> bool:
    """Keep ROMs and locally generated game corpora out of release artifacts."""
    path = Path(name.replace("\\", "/").lower())
    if path.suffix in {".nes", ".fds", ".rom", ".sfc", ".smc", ".gen", ".mdrom"}:
        return True
    if path.name in {"smb1_ju_level_scenes.json", "smb1_ju_screens.json", "smb1_ju_music.json"}:
        return True
    if "smb-rom-corpus" in path.parts or "tests/retrolarium/" in path.as_posix():
        return True
    if path.suffix == ".json" and data is not None:
        try:
            document = json.loads(data)
        except (ValueError, UnicodeError):
            return False
        if isinstance(document, dict) and isinstance(document.get("provenance"), dict):
            return document["provenance"].get("kind") == "rom-derived"
    return False


def write_zip(package: Path, output: Path) -> None:
    """The package folder as a ZIP under its own name, reproducibly: sorted
    entries, '/' separators and one fixed time. Empty folders are kept."""
    info = package / "BUILD-INFO.json"
    if info.exists():
        require_release_qualified(json.loads(info.read_text(encoding="utf-8")))
    entries = []
    for path in package.rglob("*"):
        relative = path.relative_to(package).as_posix()
        if path.is_file():
            if private_game_data(relative, path.read_bytes() if path.suffix.lower() == ".json" else None):
                raise ValueError(f"private game data cannot enter a release: {relative}")
            entries.append((relative, path))
        elif path.is_dir() and not any(path.iterdir()):
            entries.append((relative + "/", None))
    partial = output.with_name(output.name + ".partial")
    with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for relative, path in sorted(entries):
            info = zipfile.ZipInfo(f"{package.name}/{relative}", date_time=ZIP_TIME)
            if path is None:
                info.external_attr = (0o40755 << 16) | 0x10
                bundle.writestr(info, b"")
            else:
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                bundle.writestr(info, path.read_bytes(), compresslevel=9)
    partial.replace(output)


def _payload_end(stream, size: int) -> int:
    """Where the payload ends: before the certificate table of a signed setup."""
    stream.seek(0x3C)
    raw = stream.read(4)
    if len(raw) != 4:
        return size
    pe = int.from_bytes(raw, "little")
    stream.seek(pe)
    header = stream.read(26)
    if len(header) != 26 or not header.startswith(b"PE\0\0"):
        return size
    magic = int.from_bytes(header[24:26], "little")
    stream.seek(pe + 24 + (112 if magic == 0x20B else 96) + 4 * 8)
    security = stream.read(8)
    if len(security) != 8:
        return size
    start, length = struct.unpack("<II", security)
    if start == 0 or length == 0 or start + length != size:
        return size
    return start


def _payload_path(name: object) -> bool:
    return (
        isinstance(name, str)
        and bool(name)
        and "\\" not in name
        and ":" not in name
        and not name.startswith("/")
        and all(part not in ("", ".", "..") for part in name.split("/"))
    )


def read_setup_payload(setup: Path) -> tuple[str, dict[str, str]]:
    """The version and the files (path: SHA-256) of a setup program's payload,
    each unpacked and checked against its manifest hash."""
    damaged = ValueError(f"{setup.name}: the payload manifest is damaged")
    with setup.open("rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        end = _payload_end(stream, size)
        footer = None
        for padding in range(1 if end == size else 8):
            if end - padding < PAYLOAD_FOOTER:
                break
            stream.seek(end - padding - PAYLOAD_FOOTER)
            tail = stream.read(PAYLOAD_FOOTER + padding)
            if tail.startswith(PAYLOAD_MAGIC) and tail[PAYLOAD_FOOTER:].count(0) == padding:
                footer = tail[:PAYLOAD_FOOTER]
                end -= padding
                break
        if footer is None:
            raise ValueError(f"{setup.name} holds no Retrolarium Studio payload")
        manifest_offset, manifest_size = struct.unpack("<QQ", footer[len(PAYLOAD_MAGIC) :])
        if manifest_size == 0 or manifest_offset + manifest_size + PAYLOAD_FOOTER != end:
            raise damaged
        stream.seek(manifest_offset)
        try:
            manifest = json.loads(stream.read(manifest_size))
        except ValueError:
            raise damaged from None
        if not isinstance(manifest, dict) or manifest.get("format") != PAYLOAD_FORMAT:
            raise damaged
        files: dict[str, str] = {}
        for entry in manifest.get("files", []):
            name = entry.get("path")
            if not _payload_path(name) or name in files:
                raise ValueError(f"{setup.name}: invalid payload path {name!r}")
            stream.seek(int(entry["offset"]))
            packed = stream.read(int(entry["packedSize"]))
            if len(packed) != int(entry["packedSize"]) or len(packed) < 4:
                raise ValueError(f"{setup.name}: payload file {name} is truncated")
            if int.from_bytes(packed[:4], "big") != int(entry["size"]):
                raise ValueError(f"{setup.name}: payload file {name} has a wrong size")
            plain = zlib.decompress(packed[4:]) if entry["size"] else b""
            sha = hashlib.sha256(plain).hexdigest()
            if len(plain) != int(entry["size"]) or sha != str(entry["sha256"]).lower():
                raise ValueError(f"{setup.name}: payload file {name} does not match its checksum")
            files[name] = sha
        version = manifest.get("version")
        if not isinstance(version, str) or not files:
            raise damaged
        return version, files


def changelog_section(text: str, version: str) -> str:
    """The body of CHANGELOG.md's "## <version>" section."""
    heading = re.compile(r"^##\s+\[?v?" + re.escape(version) + r"\]?(?:\s.*)?$")
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if heading.match(line):
            body = []
            for following in lines[index + 1 :]:
                if re.match(r"^##?\s", following):
                    break
                body.append(following)
            section = "\n".join(body).strip()
            if not section:
                raise ValueError(f"CHANGELOG.md has an empty section for {version}")
            return section
    raise ValueError(f"CHANGELOG.md has no section for {version}; add one before releasing")


def verify_build(bin_dir: Path, allow_dirty: bool = False) -> None:
    record = json.loads((bin_dir / "native-build.json").read_text(encoding="utf-8"))
    if record.get("schema_version") != 1 or record.get("sources") != sources():
        raise ValueError("native build does not match the current Studio and Core sources; rebuild")
    if not allow_dirty and any(item["changes"] for item in record["sources"].values()):
        raise ValueError("native build contains uncommitted source changes")
    if set(record["files"]) != set(NATIVE_FILES):
        raise ValueError("native build record does not cover all packaged executables")
    for name, expected in record["files"].items():
        if digest(bin_dir / name) != expected:
            raise ValueError(f"native binary changed after the build: {name}")


def release_notes(out: Path) -> None:
    verify_core_ref()
    kit_commit = verify_kit_ref()
    version = re.search(
        r"project\([^)]*VERSION\s+(\d+\.\d+\.\d+)", (STUDIO / "CMakeLists.txt").read_text(), re.S
    ).group(1)
    changes = changelog_section((STUDIO / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    name = f"RetrolariumStudio-{version}"
    archive = out / f"{name}-win64.zip"
    setup = out / f"{name}-setup.exe"
    prefix = "RetrolariumStudio/"
    with zipfile.ZipFile(archive) as bundle:
        verify_archive_qualification(bundle, prefix)
        names = bundle.namelist()
        # ZipInfo.filename is normalized on Windows; orig_filename retains
        # the separators actually stored in the archive.
        if any("\\" in entry.orig_filename for entry in bundle.infolist()):
            raise ValueError("release archive has file names with backslashes; build it with release.py zip")
        for entry in names:
            if private_game_data(entry, bundle.read(entry) if entry.lower().endswith(".json") else None):
                raise ValueError(f"private game data cannot enter a release: {entry}")
        info = bundle.read(prefix + "BUILD-INFO.txt").decode("utf-8-sig")
        record = json.loads(bundle.read(prefix + "native-build.json"))
        if record["sources"] != sources() or any(v["changes"] for v in record["sources"].values()):
            raise ValueError("release archive is from different or uncommitted native sources")
        zipped = {
            entry[len(prefix) :]: hashlib.sha256(bundle.read(entry)).hexdigest()
            for entry in names
            if entry.startswith(prefix) and not entry.endswith("/")
        }
        for name in NATIVE_FILES:
            if name == "retrolarium-setup.exe":
                continue
            if zipped.get(name) != record["files"][name]:
                raise ValueError(f"release archive contains a different native executable: {name}")
        # What the package carries besides the native build (record-package).
        for part in record.get("package", {}).values():
            for name, expected in part["files"].items():
                if zipped.get(name) != expected:
                    raise ValueError(f"release archive contains a different {name} than its record")
        if not info.startswith(f"Retrolarium Studio {version}"):
            raise ValueError("release archive has a different version")
        if re.search(r"^Kit: " + re.escape(kit_commit) + r"\s*$", info, re.M) is None:
            raise ValueError("release archive's Kit differs from .github/kit-ref")
        verify_package_notices(bundle, prefix, version)
    payload_version, payload = read_setup_payload(setup)
    if payload_version != version:
        raise ValueError(f"{setup.name} carries version {payload_version}, not {version}")
    if payload != zipped:
        differences = sorted(set(payload) ^ set(zipped)) or sorted(n for n in payload if payload[n] != zipped[n])
        raise ValueError(f"{setup.name} and {archive.name} hold different files, first {differences[0]}")
    entries = [(setup.name, digest(setup)), (archive.name, digest(archive))]
    (out / "SHA256SUMS.txt").write_text("".join(f"{sha}  {filename}\n" for filename, sha in entries), encoding="ascii")
    text = f"""# Retrolarium Studio {version}

{changes}

## Install

Windows 10 or 11, 64-bit. Run the setup for your user, or unpack the ZIP into
a writable folder. Bring your own ROMs. The package carries Kit, Python, MAME
and OpenDiskSysROM. The application is unsigned.

[User guide](https://github.com/Retrolarium/retrolarium-studio/blob/v{version}/docs/user_guide.md)

## SHA-256

| File | SHA-256 |
| --- | --- |
"""
    text += "".join(f"| {filename} | {sha} |\n" for filename, sha in entries)
    text += "\n## Build provenance\n\n~~~text\n" + info.rstrip() + "\n~~~\n"
    (out / "release-notes.md").write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    source = sub.add_parser("record-source")
    source.add_argument("output", type=Path)
    build = sub.add_parser("record-build")
    build.add_argument("bin", type=Path)
    build.add_argument("source_record", type=Path)
    build.add_argument("--qt-image", help="the ID of the Qt SDK image the build ran in")
    verify = sub.add_parser("verify-build")
    verify.add_argument("bin", type=Path)
    verify.add_argument("--allow-dirty", action="store_true")
    package = sub.add_parser("record-package")
    package.add_argument("package", type=Path)
    package.add_argument("--python-version", required=True)
    archive = sub.add_parser("zip")
    archive.add_argument("package", type=Path)
    archive.add_argument("output", type=Path)
    notes = sub.add_parser("notes")
    notes.add_argument("out", type=Path)
    notes.add_argument("--sevenzip", default="7zz", help="7-Zip data reader for the styled LLVM bootstrap")
    matrix = sub.add_parser("matrix", help="inspect all four candidate packages without approving publication")
    matrix.add_argument("out", type=Path)
    matrix.add_argument("--version", required=True)
    core_ref = sub.add_parser("verify-core-ref")
    core_ref.add_argument("--allow-mismatch", action="store_true")
    kit_ref = sub.add_parser("verify-kit-ref")
    kit_ref.add_argument("--allow-mismatch", action="store_true")
    notices = sub.add_parser("package-notices")
    notices.add_argument("package", type=Path)
    notices.add_argument("--version", required=True)
    args = parser.parse_args()
    try:
        if args.command == "record-source":
            write(args.output, sources())
        elif args.command == "record-build":
            record_build(args.bin, args.source_record, args.qt_image)
        elif args.command == "verify-build":
            verify_build(args.bin, args.allow_dirty)
        elif args.command == "record-package":
            record_package(args.package, args.python_version)
        elif args.command == "zip":
            write_zip(args.package, args.output)
        elif args.command == "verify-core-ref":
            verify_core_ref(args.allow_mismatch)
        elif args.command == "verify-kit-ref":
            verify_kit_ref(args.allow_mismatch)
        elif args.command == "package-notices":
            package_notices(args.package, args.version)
        elif args.command == "matrix":
            import release_matrix

            release_matrix.prepare(args.out, args.version)
        else:
            if (args.out / "release-manifest.json").exists():
                import release_matrix

                release_matrix.notes(args.out, args.sevenzip)
            else:
                release_notes(args.out)
    except (OSError, ValueError, KeyError, TypeError, zlib.error, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
