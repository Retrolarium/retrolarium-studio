"""Positive build/packaging contracts, without ROMs or target execution."""

import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/build"))
from build_targets import TARGETS, windows_target  # noqa: E402
from posix_package import odc_payload  # noqa: E402
from release_matrix import cpio_members  # noqa: E402


class PositiveBuildTests(unittest.TestCase):
    def test_four_targets_keep_the_existing_kit_hosts(self):
        self.assertEqual(set(TARGETS), {"win-i386", "win-amd64", "linux-amd64", "macos-amd64"})
        self.assertEqual([windows_target(arch) for arch in ("x86", "x64")], ["win-i386", "win-amd64"])
        self.assertEqual(TARGETS["macos-amd64"]["host"], "macos-x86_64")
        self.assertEqual(TARGETS["linux-amd64"]["host"], "linux-x86_64")
        for profile in TARGETS.values():
            self.assertRegex(profile["sdk_image"], r"^sha256:[0-9a-f]{64}$")
        lock = json.loads((ROOT / "tools/windows/inputs.lock.json").read_text())
        for arch in ("x86", "x64"):
            self.assertEqual(TARGETS[windows_target(arch)]["sdk_image"], lock["architectures"][arch]["sdk_image"])

    def test_component_payload_roundtrip_is_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = root / "stage"
            folder = stage / "Applications/Synthetic.app/Contents/Resources"
            folder.mkdir(parents=True)
            (folder / "sample.txt").write_bytes(b"synthetic package data")
            first, second = root / "first", root / "second"
            odc_payload(stage, first, 1234567890)
            odc_payload(stage, second, 1234567890)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            files = {name: (mode, data) for name, mode, data in cpio_members(first.read_bytes())}
            mode, data = files["./Applications/Synthetic.app/Contents/Resources/sample.txt"]
            self.assertTrue(stat.S_ISREG(mode))
            self.assertEqual(data, b"synthetic package data")


if __name__ == "__main__":
    unittest.main()
