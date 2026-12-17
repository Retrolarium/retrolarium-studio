"""ROM-free orchestration checks; no executable, network or security suites."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

STUDIO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("windows_build", STUDIO / "tools/build/win.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


class WindowsBuildTests(unittest.TestCase):
    def test_build_info_reports_the_same_qualification_as_json(self):
        recipe = STUDIO / "tools/windows"
        with patch.object(sys, "path", [str(recipe), *sys.path]), patch.dict(sys.modules):
            spec = importlib.util.spec_from_file_location("windows_package", recipe / "package.py")
            package = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(package)
        info = {"version": "sample", "base_commits": {"studio": "abcd"}, "qt_sdk_image": "qt"}
        for qualified in (False, True):
            with self.subTest(qualified=qualified):
                text = package.build_info_text(dict(info, release_qualified=qualified))
                self.assertIn("studio: abcd\nLLVM SDK: qt\n", text)
                self.assertEqual("public-release qualification pending" in text, not qualified)
                self.assertEqual("Public release package." in text, qualified)

    def test_command_keeps_architectures_and_spaced_paths_separate(self):
        with tempfile.TemporaryDirectory(prefix="windows build ") as directory:
            root = Path(directory)
            args = SimpleNamespace(
                out=root,
                qt_kit=root / "Qt SDK",
                cache_prefix="test",
                epoch="42",
                jobs=2,
                version="0.3.0-local",
                styled_installer=False,
            )
            lock = {"architectures": {"x86": {}, "x64": {}}}
            images = {"x86": "image32", "x64": "image64"}
            with patch.object(build, "run"):
                for arch in ["x86", "x64"]:
                    cmd = build.command(arch, args, lock, images, root / "provenance.json")
                    self.assertEqual(cmd[cmd.index("--arch") + 1], arch)
                    self.assertIn(images[arch], cmd)
                    self.assertIn("type=bind,source=" + str(root / "Qt SDK") + ",target=/longreach,readonly", cmd)
                    self.assertFalse(any(value in cmd for value in ["--xp", "--win7", "cl.exe", "wine", "msbuild"]))
                    self.assertNotIn("--styled-installer", cmd)
                args.styled_installer = True
                for arch in ["x86", "x64"]:
                    self.assertIn(
                        "--styled-installer", build.command(arch, args, lock, images, root / "provenance.json")
                    )

    def test_cached_input_hash_mismatch_stops_before_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source.tgz").write_bytes(b"changed")
            lock = {
                "downloads": {"source": {"file": "source.tgz", "url": "https://example.invalid", "sha256": "0" * 64}}
            }
            with patch.object(build.urllib.request, "urlopen") as request:
                with self.assertRaisesRegex(ValueError, "Cached input hash mismatch"):
                    build.fetch_inputs(lock, root)
                request.assert_not_called()

    def test_one_failed_architecture_does_not_report_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            studio = root / "retrolarium-studio"
            recipe = studio / "tools/windows"
            recipe.mkdir(parents=True)
            (studio / ".github").mkdir()
            for dep in ["core", "kit"]:
                (studio / ".github" / (dep + "-ref")).write_text("head")
            lock = {
                "architectures": {
                    arch: {"sdk_image": "image-" + arch, "sdk_profile": arch, "kit_host": "windows-" + arch}
                    for arch in ["x86", "x64"]
                },
                "downloads": {},
            }
            (recipe / "inputs.lock.json").write_text(json.dumps(lock))
            sdk = root / "sdk"
            for arch in ["x86", "x64"]:
                path = sdk / "cmake/qt5" / ("toolchain-win-" + arch + "-llvm.cmake")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("")
            attempted = []

            def docker_command(arch, *args):
                attempted.append(arch)
                return ["fake", arch]

            def fake_run(*args, **kwargs):
                if any(str(arg).endswith("package_kit.py") for arg in args):
                    Path(args[-1]).mkdir(parents=True)
                if args[-1] == "x86":
                    raise subprocess.CalledProcessError(1, args)

            def inspect_image(command, **kwargs):
                self.assertEqual(command, ["docker", "image", "inspect", "image-x86"])
                return json.dumps([{"Id": command[-1], "Config": {"Labels": None}}]).encode()

            with (
                patch.object(build, "ROOT", studio),
                patch.object(
                    build, "stage_kit_sources", side_effect=lambda destination, host: destination.mkdir(parents=True)
                ),
                patch.object(build, "check_disk_space"),
                patch.object(build, "fetch_inputs"),
                patch.object(build, "fetch_asl_source"),
                patch.object(build, "cache_ready", return_value=True),
                patch.object(build, "RECIPE", recipe),
                patch.object(build, "identity", return_value={"commit": "head"}),
                patch.object(build, "git", return_value=b"42"),
                patch.object(build, "command", side_effect=docker_command),
                patch.object(build, "run", side_effect=fake_run),
                patch.object(build.subprocess, "check_output", side_effect=inspect_image),
            ):
                code = build.main(
                    [
                        "--arch",
                        "i386",
                        "--qt-kit",
                        str(sdk),
                        "--work",
                        str(root / "output"),
                        "--out",
                        str(root / "delivery"),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertEqual(set(attempted), {"x86"})
            self.assertEqual(json.loads((root / "output/build-result.json").read_text())["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
