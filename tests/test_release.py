from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest import mock
import zlib

SPEC = importlib.util.spec_from_file_location(
    "studio_release", Path(__file__).resolve().parents[1] / "tools/release.py"
)
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)

CHANGELOG = """# Changelog

## 0.3.0

Not this one.

## 0.2.0

The release's own words.

### Details

Kept with it.

## 0.1.0

Older.
"""


def make_setup(path: Path, package: Path, version: str) -> None:
    """A setup program as InstallerPackage::create writes it: a stub, every
    file qCompress-ed, the JSON manifest and the footer."""
    data = bytearray(b"MZ setup stub")
    stub_size = len(data)
    files = []
    for item in sorted(p for p in package.rglob("*") if p.is_file()):
        plain = item.read_bytes()
        packed = len(plain).to_bytes(4, "big") + zlib.compress(plain, 9)
        files.append(
            {
                "path": item.relative_to(package).as_posix(),
                "offset": len(data),
                "size": len(plain),
                "packedSize": len(packed),
                "sha256": hashlib.sha256(plain).hexdigest(),
            }
        )
        data += packed
    manifest = json.dumps({"format": 1, "version": version, "stubSize": stub_size, "files": files}).encode()
    offset = len(data)
    data += manifest
    data += release.PAYLOAD_MAGIC + struct.pack("<QQ", offset, len(manifest))
    path.write_bytes(bytes(data))


class PayloadTests(unittest.TestCase):
    def test_setup_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "RetrolariumStudio"
            (package / "tools").mkdir(parents=True)
            (package / "tools/rlcore.exe").write_bytes(b"synthetic helper")
            setup = root / "setup.exe"
            make_setup(setup, package, "0.3.0")
            version, files = release.read_setup_payload(setup)
            self.assertEqual(version, "0.3.0")
            self.assertEqual(files, {"tools/rlcore.exe": hashlib.sha256(b"synthetic helper").hexdigest()})

    def test_changelog_sections(self):
        self.assertEqual(release.changelog_section(CHANGELOG, "0.1.0"), "Older.")
        self.assertEqual(release.changelog_section("## [0.2.0] - 2026-11-01\n\nText.\n", "0.2.0"), "Text.")

    def test_invalid_or_damaged_setup_is_refused(self):
        # Rejection cases run on GitHub, not in local positive acceptance.
        with tempfile.TemporaryDirectory() as directory:
            setup = Path(directory) / "setup.exe"
            setup.write_bytes(b"MZ just a program" * 4)
            with self.assertRaisesRegex(ValueError, "no Retrolarium Studio payload"):
                release.read_setup_payload(setup)


class CorePinTests(unittest.TestCase):
    def test_mismatch_requires_explicit_development_override(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".github").mkdir()
            (root / ".github/core-ref").write_text("1" * 40 + "\n")
            with mock.patch.object(release, "STUDIO", root), mock.patch.object(release, "git", return_value=b"2" * 40):
                with self.assertRaisesRegex(ValueError, "Core HEAD differs"):
                    release.verify_core_ref()
                release.verify_core_ref(allow_mismatch=True)
            with mock.patch.object(release, "STUDIO", root), mock.patch.object(release, "git", return_value=b"1" * 40):
                release.verify_core_ref()


class KitPinTests(unittest.TestCase):
    def test_selected_kit_matches_the_exact_studio_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".github").mkdir()
            (root / ".github/kit-ref").write_text("1" * 40 + "\n")
            with mock.patch.object(release, "STUDIO", root), mock.patch.object(release, "git", return_value=b"1" * 40):
                self.assertEqual("1" * 40, release.verify_kit_ref())

    def test_a_different_kit_requires_an_explicit_development_override(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".github").mkdir()
            (root / ".github/kit-ref").write_text("1" * 40 + "\n")
            with mock.patch.object(release, "STUDIO", root), mock.patch.object(release, "git", return_value=b"2" * 40):
                with self.assertRaisesRegex(ValueError, "Kit HEAD differs"):
                    release.verify_kit_ref()
                self.assertEqual("2" * 40, release.verify_kit_ref(allow_mismatch=True))


class ReleaseVersionTests(unittest.TestCase):
    def test_changelog_and_windows_resources_follow_the_cmake_version(self):
        root = Path(release.__file__).resolve().parents[1]
        cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
        version = re.search(r"project\(\s*RetrolariumStudio\s+VERSION\s+(\d+\.\d+\.\d+)", cmake).group(1)
        changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(version, re.search(r"^## (\d+\.\d+\.\d+)\b", changelog, re.M).group(1))
        self.assertTrue(release.changelog_section(changelog, version))
        self.assertIn('set(RETROLARIUM_STUDIO_BUILD_VERSION "${PROJECT_VERSION}" CACHE STRING', cmake)
        for name in ("resources/version.rc.in", "installer/win32/retrolarium-setup.rc.in"):
            resource = (root / name).read_text(encoding="utf-8")
            self.assertIn("@RETROLARIUM_STUDIO_BUILD_VERSION@", resource)
            self.assertIn("@PROJECT_VERSION_MAJOR@,@PROJECT_VERSION_MINOR@,@PROJECT_VERSION_PATCH@", resource)


if __name__ == "__main__":
    unittest.main()
