"""Positive build/packaging contracts, without ROMs or target execution."""

import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/build"))
from build_targets import TARGETS, windows_target  # noqa: E402
from posix_package import link_studio_resources, odc_payload  # noqa: E402
from release_matrix import cpio_members  # noqa: E402
from package_readme import write_readme  # noqa: E402
from elf_requirements import versions, check  # noqa: E402


class PositiveBuildTests(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "POSIX packaging runs in Linux")
    def test_installed_studio_finds_the_packaged_resources(self):
        for target in ("linux-amd64", "macos-amd64"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                app = Path(directory)
                mac = target == "macos-amd64"
                binary = app / "Contents/MacOS" if mac else app
                resources = app / "Contents/Resources" if mac else app
                binary.mkdir(parents=True, exist_ok=True)
                for name in ("kit/rltool.py", "python/python.exe", "mame/consoles.exe", "THIRD-PARTY.txt"):
                    actual = resources / (name.removesuffix(".exe") if not mac and name.startswith("mame/") else name)
                    actual.parent.mkdir(parents=True, exist_ok=True)
                    actual.write_text(name)
                link_studio_resources(target, app)
                for name in ("kit/rltool.py", "python/python.exe", "mame/consoles.exe", "THIRD-PARTY.txt"):
                    self.assertEqual((binary / name).read_text(), name)

    def test_package_readmes_use_the_target_requirements(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            for target, profile in TARGETS.items():
                info = {
                    "version": "0.3.0",
                    "base_commits": {name: "a" * 40 for name in ("studio", "kit", "core")},
                    "qt_sdk_image": profile["sdk_image"],
                }
                write_readme(destination, info, target)
                self.assertIn(profile["minimum_os"], (destination / "README.txt").read_text())

    def test_remote_mac_records_host_separately_from_compiler_sdk(self):
        import posix_host

        with (
            mock.patch.object(posix_host.platform, "system", return_value="Darwin"),
            mock.patch.object(posix_host.platform, "machine", return_value="x86_64"),
            mock.patch.object(posix_host.platform, "mac_ver", return_value=("13.6", (), "")),
            mock.patch.object(posix_host.subprocess, "check_output", side_effect=["Mac-example", "linux/x86_64"]),
            mock.patch.object(
                posix_host.subprocess,
                "run",
                return_value=mock.Mock(returncode=0, stdout="0"),
            ),
            mock.patch(
                "release_matrix.sdk_record",
                return_value={
                    "build_host": {
                        "model": "Mac-example",
                        "architecture": "x86_64",
                        "macos": "13.6",
                        "recipe": "docker",
                        "docker_server": "linux/x86_64",
                        "virtualized": False,
                    }
                },
            ),
        ):
            host = posix_host.mac_build_host(True)
            self.assertIs(host["virtualized"], False)
            self.assertEqual(host["model"], "Mac-example")
            self.assertEqual(host["macos"], "13.6")
            self.assertEqual(host["docker_server"], "linux/x86_64")
            self.assertEqual(host["recipe"], "docker")
            self.assertNotIn("host_sdk", host)
            self.assertNotIn("xcode", host)

    def test_isolated_python_launchers_disable_bytecode(self):
        for name in ("posix_runtime", "linux_python"):
            script = (ROOT / "tools/build" / (name + ".py")).read_text()
            self.assertIn(' -I -B "$@"', script)
            self.assertNotIn("PYTHONDONTWRITEBYTECODE", script)

    def test_elf_maxima_report_relative_paths(self):
        import elf_requirements

        with tempfile.TemporaryDirectory() as directory:
            for name in ("a", "b", "c"):
                (Path(directory) / name).write_bytes(b"\x7fELF")
            with mock.patch.object(
                elf_requirements.subprocess,
                "check_output",
                side_effect=["Version needs section GLIBC_" + v for v in ("2.9", "2.34", "2.34")],
            ):
                _, requirements, providers = elf_requirements.inspect(Path(directory))
            self.assertEqual(requirements, {"GLIBC": "2.34"})
            self.assertEqual(providers, {"GLIBC": ["b", "c"]})

    def test_elf_requirements_ignore_provided_symbol_versions(self):
        requirements = versions(
            "Version definition section: GLIBC_9.99\nVersion needs section: GLIBC_2.9 GLIBC_2.34 GLIBCXX_3.4.30 CXXABI_1.3.13"
        )
        self.assertEqual(requirements, TARGETS["linux-amd64"]["minimum_abi"])
        check(requirements, TARGETS["linux-amd64"]["minimum_abi"])

    def test_private_linux_python_preserves_notices_and_prunes_development_files(self):
        import linux_python
        import tarfile

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            inputs.mkdir()
            source = root / "source"
            source.mkdir()
            files = [
                "bin/python3.11",
                "lib/python3.11/LICENSE.txt",
                "lib/python3.11/lib-dynload/_tkinter.synthetic.so",
                "lib/python3.11/lib-dynload/_testsynthetic.so",
                "lib/python3.11/tkinter/test.py",
                "lib/python3.11/test/test.py",
                "lib/python3.11/site-packages/pip.py",
                "include/Python.h",
                "lib/libpython3.11.a",
                "lib/libtcl9.0.so",
                "lib/tcl9.0/clock.tcl",
                "lib/thread3.0.7/worker.tcl",
            ]
            for name in files:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"synthetic runtime data")
            (source / "bin/python3").write_bytes(b"synthetic interpreter")
            with tarfile.open(inputs / "python.tar.gz", "w:gz") as archive:
                archive.add(source, arcname="python")
            notices = root / "notice-source"
            notices.mkdir()
            for name in ("LICENSE", "LICENSE.openssl-3.txt", "python-licenses.rst"):
                (notices / name).write_bytes(b"synthetic notice")
            with tarfile.open(inputs / "notices.tar.gz", "w:gz") as archive:
                archive.add(notices, arcname="notices")
            for name in ("cacert.pem", "certifi-LICENSE.txt"):
                (inputs / name).write_bytes(b"synthetic CA notice")
            records = {
                "python-linux": {
                    "file": "python.tar.gz",
                    "version": "3.11.18",
                    "provider": "python-build-standalone",
                    "sha256": "a" * 64,
                    "url": "https://example.invalid/python",
                },
                "python-linux-notices": {"file": "notices.tar.gz", "sha256": "b" * 64},
            }
            (root / "provenance.json").write_text(json.dumps({"inputs": records}))
            destination = root / "python"
            with (
                mock.patch.object(linux_python, "OUT", root),
                mock.patch.object(linux_python, "CACHE", root),
                mock.patch.object(linux_python, "relocate_shim", return_value={"path": "lib/libpython3.so"}),
            ):
                info = linux_python.stage(destination)
            self.assertEqual(info["sha256"], records["python-linux"]["sha256"])
            self.assertTrue((destination / "bin/python3").is_file())
            self.assertEqual((destination / "licenses/LICENSE.openssl-3.txt").read_bytes(), b"synthetic notice")
            for removed in (
                "include",
                "lib/libpython3.11.a",
                "lib/python3.11/tkinter",
                "lib/python3.11/test",
                "lib/python3.11/site-packages/pip.py",
                "lib/libtcl9.0.so",
                "lib/tcl9.0",
                "lib/thread3.0.7",
                "lib/python3.11/lib-dynload/_tkinter.synthetic.so",
                "lib/python3.11/lib-dynload/_testsynthetic.so",
            ):
                self.assertFalse((destination / removed).exists())
            self.assertIn('exec "$base/bin/python3" -I -B', (destination / "python.exe").read_text())

    def test_four_targets_keep_the_existing_kit_hosts(self):
        self.assertEqual(set(TARGETS), {"win-i386", "win-amd64", "linux-amd64", "macos-amd64"})
        self.assertEqual([windows_target(arch) for arch in ("x86", "x64")], ["win-i386", "win-amd64"])
        self.assertEqual(TARGETS["macos-amd64"]["host"], "macos-x86_64")
        self.assertEqual(TARGETS["linux-amd64"]["host"], "linux-x86_64")
        for profile in TARGETS.values():
            self.assertRegex(profile["sdk_image"], r"^sha256:[0-9a-f]{64}$")
        review = json.loads((ROOT / "packaging/release-qualification.json").read_text())["targets"]
        for arch in ("x86", "x64"):
            target = windows_target(arch)
            self.assertEqual(TARGETS[target]["longreach_crt"]["profile"], "xp-" + arch)
            for field in ("sdk_image", "longreach_crt", "crt_license_sha256"):
                self.assertEqual(TARGETS[target][field], review[target][field])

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


class BuildRefusalTests(unittest.TestCase):
    # Rejection cases run in GitHub CI, not local acceptance.
    def test_abi_increase_requires_an_explicit_contract_update(self):
        with self.assertRaisesRegex(ValueError, "exceeds the declared ABI"):
            check({"GLIBC": "2.35"}, TARGETS["linux-amd64"]["minimum_abi"])

    def test_unlisted_abi_family_is_not_silently_approved(self):
        with self.assertRaisesRegex(ValueError, "exceeds the declared ABI"):
            check({"GLIBCXX": "3.4.30"}, {"GLIBC": "2.34"})


if __name__ == "__main__":
    unittest.main()
