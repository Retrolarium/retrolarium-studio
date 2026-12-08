"""Pinned inputs and extraction checks for the local legacy-Python recipe."""

import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re


def load_pins(path: Path):
    if not path.is_file():
        raise ValueError(f"repository input pins are missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def require_pin(record, name):
    if (
        not isinstance(record, dict)
        or not isinstance(record.get("sha256"), str)
        or re.fullmatch(r"[0-9a-f]{64}", record["sha256"]) is None
    ):
        raise ValueError(f"a repository-pinned SHA-256 is required for {name}")
    if not isinstance(record.get("url"), str) or not record["url"].startswith("https://"):
        raise ValueError(f"a repository-pinned HTTPS URL is required for {name}")
    return record


def verify_sha256(path: Path, expected: str) -> str:
    if not isinstance(expected, str) or re.fullmatch(r"[0-9a-f]{64}", expected) is None:
        raise ValueError(f"a pinned SHA-256 is required for {path.name}")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path.name}: expected {expected}, got {actual}")
    return actual


def safe_destination(root: Path, name: str) -> Path:
    portable = PurePosixPath(name)
    if portable.is_absolute() or PureWindowsPath(name).drive or "\\" in name or ".." in portable.parts:
        raise ValueError(f"archive member must stay inside its destination: {name}")
    target = root.joinpath(*portable.parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"archive member must stay inside its destination: {name}")
    return target


def check_zip_paths(archive, root: Path) -> None:
    for member in archive.infolist():
        safe_destination(root, member.filename)


def write_source_patch(root: Path, source: Path) -> None:
    """Recreate the combined patch from every original source backup."""
    import difflib

    patch = []
    for name, relative in (
        ("pyproject.props", "PCbuild/pyproject.props"),
        ("posixmodule.c", "Modules/posixmodule.c"),
        ("_winapi.c", "Modules/_winapi.c"),
    ):
        backup = root / (name + ".original")
        if backup.is_file():
            patch.extend(
                difflib.unified_diff(
                    backup.read_text(encoding="utf-8-sig").splitlines(True),
                    (source / relative).read_text(encoding="utf-8-sig").splitlines(True),
                    fromfile="a/" + relative,
                    tofile="b/" + relative,
                )
            )
    (root / "python-yy.patch").write_text("".join(patch), encoding="utf-8", newline="\n")
