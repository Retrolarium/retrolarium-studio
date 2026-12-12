"""Record native build provenance, zip the package and generate release notes from packaged files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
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
        value = hashlib.sha256()
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(data)
        return value.hexdigest()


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
        raise ValueError("Package has no BUILD-INFO.json") from None
    require_release_qualified(json.loads(raw))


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify four-platform packages and prepare qualified release notes.")
    sub = parser.add_subparsers(dest="command", required=True)
    matrix = sub.add_parser("matrix", help="Inspect all four local candidates without approving publication")
    matrix.add_argument("out", type=Path)
    matrix.add_argument("--version", required=True)
    notes = sub.add_parser("notes", help="Require the exact matrix, clean pins and reviewed SDKs")
    notes.add_argument("out", type=Path)
    notes.add_argument("--sevenzip", default="7zz")
    for dependency in ("core", "kit"):
        sub.add_parser("verify-" + dependency + "-ref")
    args = parser.parse_args()
    try:
        if args.command == "verify-core-ref":
            verify_core_ref()
        elif args.command == "verify-kit-ref":
            verify_kit_ref()
        else:
            import release_matrix

            if args.command == "matrix":
                release_matrix.prepare(args.out, args.version)
            else:
                release_matrix.notes(args.out, args.sevenzip)
    except (OSError, ValueError, KeyError, TypeError, zlib.error, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
