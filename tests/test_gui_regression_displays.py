"""ROM-free functional checks of explicit display acceptance contracts."""

import copy
import importlib.util
from pathlib import Path
import unittest
import tempfile
from types import SimpleNamespace
from unittest import mock
import plistlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("display_profiles", ROOT / "tools/gui_regression/display_profiles.py")
profiles = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profiles)


class DisplayReportEncodingTests(unittest.TestCase):
    def test_unicode_report_is_read_as_utf8(self):
        with mock.patch.object(sys, "path", [str(ROOT / "tools/gui_regression"), *sys.path]):
            import run_displays
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "report.json").write_text(
                json.dumps({"status": "MISSING_INPUT", "stop_reason": "Папка с ROM — 日本語"}, ensure_ascii=False),
                encoding="utf-8",
            )
            read = Path.read_text

            def decode(path, **kwargs):
                return read(path, encoding=kwargs.get("encoding", "ascii"))

            with mock.patch.object(Path, "read_text", decode):
                result = run_displays.attempt_result({"id": "example"}, {}, root, 2)
            self.assertEqual(result["status"], "MISSING_INPUT")
            self.assertEqual(result["reason"], "Папка с ROM — 日本語")


class DisplayProfileTests(unittest.TestCase):
    def setUp(self):
        self.profile = next(p for p in profiles.default_profiles() if p["id"] == "fhd-150")
        stage = dict(
            platform="xcb",
            fits_work_area=True,
            device_pixel_ratio=1.5,
            framebuffer=[1920, 1080],
            required_controls_accessible=True,
            typography=dict(body_css_pixels=13.0, body_resolved_pixels=13),
            kind_rail_controls_fit=True,
        )
        self.report = dict(
            display_acceptance=dict(
                profile=self.profile,
                verified=True,
                checks=[dict(stage, stage=s) for s in ("initial-window", "project-ready", "reopened-edit")],
            )
        )

    def test_matrix_has_every_resolution_and_fractional_scale(self):
        rows = profiles.default_profiles()
        self.assertEqual(16, len(rows))
        self.assertEqual(16, len({r["id"] for r in rows}))
        self.assertEqual(
            {(1280, 1024), (1920, 1080), (2560, 1440), (3840, 2160), (7680, 4320)},
            {tuple(r["framebuffer"]) for r in rows},
        )
        self.assertTrue({1.25, 1.5, 1.75, 2.5} <= {r["scale"] for r in rows})

    def test_invalid_or_nonfinite_profiles_are_rejected(self):
        for key, value in (
            ("id", "../escape"),
            ("scale", True),
            ("scale", float("nan")),
            ("scale", float("inf")),
            ("scale", 0),
            ("scale", 5),
            ("framebuffer", [1920]),
            ("framebuffer", [False, 1080]),
            ("platform", "offscreen"),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                profiles.validate_profile(dict(self.profile, **{key: value}))

    def test_environment_is_per_child_and_removes_conflicting_factors(self):
        original = {
            "DISPLAY": ":91",
            "QT_SCALE_FACTOR": "9",
            "QT_SCREEN_SCALE_FACTORS": "7;8",
            "QT_FONT_DPI": "999",
            "QT_QPA_PLATFORM": "offscreen",
            "HOME": "/private/run",
        }
        before = dict(original)
        result = profiles.profile_environment(original, self.profile)
        self.assertEqual(original, before)
        self.assertEqual("1.5", result["QT_SCALE_FACTOR"])
        self.assertEqual("xcb", result["QT_QPA_PLATFORM"])
        self.assertEqual(":91", result["DISPLAY"])
        self.assertNotIn("QT_SCREEN_SCALE_FACTORS", result)
        self.assertNotIn("QT_FONT_DPI", result)

    def test_actual_loaded_and_reopened_evidence_passes(self):
        profiles.verify_result(self.report, self.profile)

    def test_missing_or_false_native_evidence_cannot_pass(self):
        for key in ("profile", "verified", "checks"):
            report = copy.deepcopy(self.report)
            report["display_acceptance"].pop(key)
            with self.subTest(key=key), self.assertRaises(ValueError):
                profiles.verify_result(report, self.profile)

    def test_wrong_platform_framebuffer_scale_or_clipped_controls_fail(self):
        for key, value in (
            ("platform", "offscreen"),
            ("framebuffer", [1600, 1000]),
            ("device_pixel_ratio", 1),
            ("device_pixel_ratio", float("nan")),
            ("fits_work_area", False),
            ("required_controls_accessible", False),
            ("kind_rail_controls_fit", False),
        ):
            report = copy.deepcopy(self.report)
            report["display_acceptance"]["checks"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                profiles.verify_result(report, self.profile)

    def test_old_cocoa_font_size_fails_even_when_the_window_fits(self):
        self.report["display_acceptance"]["checks"][1]["typography"]["body_resolved_pixels"] = 10
        with self.assertRaisesRegex(ValueError, "body font"):
            profiles.verify_result(self.report, self.profile)

    def test_initial_window_alone_does_not_cover_a_loaded_editor(self):
        self.report["display_acceptance"]["checks"] = self.report["display_acceptance"]["checks"][:1]
        with self.assertRaises(ValueError):
            profiles.verify_result(self.report, self.profile)


class MacosDisplayBuildTests(unittest.TestCase):
    def test_bundle_template_declares_native_retina_support(self):
        info = plistlib.loads((ROOT / "resources/macos/Info.plist.in").read_bytes())
        self.assertIs(True, info["NSHighResolutionCapable"])
        self.assertEqual("NSApplication", info["NSPrincipalClass"])
        self.assertEqual("APPL", info["CFBundlePackageType"])

    def test_current_mac_bundle_precedes_a_stale_plain_executable(self):
        spec = importlib.util.spec_from_file_location("mac_gui_runner", ROOT / "tools/gui_regression/run.py")
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            name = "retrolarium-gui-regression"
            (root / name).write_text("old plain build")
            binary = root / (name + ".app") / "Contents/MacOS" / name
            binary.parent.mkdir(parents=True)
            binary.write_text("current native bundle")
            with (
                mock.patch.object(runner.sys, "platform", "darwin"),
                mock.patch.object(runner, "os", SimpleNamespace(name="posix")),
            ):
                self.assertEqual(binary, runner.studio_executable(root))

    def test_toolchain_provenance_uses_the_actual_darwin_host(self):
        spec = importlib.util.spec_from_file_location("mac_gui_provenance", ROOT / "tools/gui_regression/run.py")
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        with (
            tempfile.TemporaryDirectory() as temporary,
            mock.patch.object(runner.platform, "system", return_value="Darwin"),
            mock.patch.object(runner.platform, "machine", return_value="x86_64"),
        ):
            result = runner.toolchain_evidence(Path(temporary))
            self.assertEqual("macos-x86_64", result["host"])


class DisplayAttemptAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with mock.patch.object(sys, "path", [str(ROOT / "tools/gui_regression"), *sys.path]):
            spec = importlib.util.spec_from_file_location(
                "display_suite_audit", ROOT / "tools/gui_regression/run_displays.py"
            )
            cls.suite = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.suite)

    def setUp(self):
        self.case = dict(id="example", expected_sha256="reviewed", input_sha256="input")
        self.report = dict(status="PASS", scenario_id="example", actual_sha256="reviewed", rom_path="input.nes")

    def test_pass_rechecks_native_geometry_artifact_semantics_and_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "report.json").write_text(json.dumps(self.report))
            with (
                mock.patch.object(self.suite.display_profiles, "verify_result") as geometry,
                mock.patch.object(self.suite.inventory, "clean_passes", return_value=["one"]) as audit,
                mock.patch.object(self.suite.run, "sha256_file", return_value="input") as sha,
            ):
                result = self.suite.attempt_result(self.case, {"id": "profile"}, root, 0)
            self.assertEqual("PASS", result["status"])
            geometry.assert_called_once_with(self.report, {"id": "profile"})
            audit.assert_called_once_with(self.case, [(root / "report.json", self.report)])
            sha.assert_called_once_with(Path("input.nes"))

    def test_a_claimed_pass_without_current_artifact_evidence_is_a_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "report.json").write_text(json.dumps(self.report))
            with (
                mock.patch.object(self.suite.display_profiles, "verify_result"),
                mock.patch.object(self.suite.inventory, "clean_passes", return_value=[]),
            ):
                result = self.suite.attempt_result(self.case, {}, root, 0)
            self.assertEqual("FAIL", result["status"])
            self.assertIn("artifact evidence", result["reason"])


if __name__ == "__main__":
    unittest.main()
