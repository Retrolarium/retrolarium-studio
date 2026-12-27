"""ROM-free verification of retained source GUI roundtrip artifacts."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools/gui_regression"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("gui_source_runner", TOOLS / "run_source.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class SourceGuiEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        original, edited = bytes((0, 0, 0, 0)), bytes((0, 1, 0, 0))
        self.recipe = {
            "input_sha256": hashlib.sha256(original).hexdigest(),
            "expected_sha256": hashlib.sha256(edited).hexdigest(),
            "artifact_size": 4,
            "expected_rom_diff_offsets": [1],
        }
        builds = []
        for stage in ("unmodified", "edited", "after-undo", "after-redo", "after-reopen"):
            data = original if stage in ("unmodified", "after-undo") else edited
            path = self.root / (stage + ".nes")
            path.write_bytes(data)
            builds.append({"stage": stage, "path": str(path), "sha256": hashlib.sha256(data).hexdigest()})
        self.report = {"status": "BASELINE_PENDING", "workflow_result": {"complete": True}, "workflow_builds": builds}

    def test_exact_five_builds_remain_pending_explicit_baseline_review(self):
        result = runner.verify_roundtrip(self.report, self.recipe, self.root)
        self.assertTrue(result["roundtrip_verified"])
        self.assertEqual(result["status"], "BASELINE_PENDING")
        self.assertEqual(result["changed_offsets"], [1])

    def test_catalog_pass_requires_independent_evidence_for_all_five_builds(self):
        self.report.update(status="PASS", actual_sha256=self.recipe["expected_sha256"])
        self.recipe["workflow"] = {"kind": "source-project-roundtrip"}
        self.report["workflow_result"]["kind"] = "source-project-roundtrip"
        original = self.root / "unmodified.nes"
        runner.gui.verify_workflow_result(self.report, self.recipe, original, self.root)
        self.assertTrue(self.report["workflow_verified"])
        self.report["workflow_builds"][-1]["path"] = self.report["workflow_builds"][1]["path"]
        with self.assertRaisesRegex(ValueError, "separate retained ROM"):
            runner.gui.verify_workflow_result(self.report, self.recipe, original, self.root)

    def test_mac_playtest_uses_the_same_bundle_as_kit(self):
        app = self.root / "Retrolarium Studio.app"
        resources = app / "Contents/Resources"
        kit = resources / "kit"
        kit.mkdir(parents=True)
        (kit / "rltool.py").touch()
        mame = resources / "mame/consoles.exe"
        mame.parent.mkdir()
        mame.touch()
        with mock.patch.object(sys, "platform", "darwin"):
            for root in (app, app / "Contents/MacOS", resources):
                self.assertEqual(runner.gui.effective_kit(root, self.root), kit.resolve())
                self.assertEqual(runner.gui.playtest_mame(root), mame)

    def test_playtest_requires_native_evidence(self):
        self.recipe["playtest"] = {"stage": 3}
        with self.assertRaisesRegex(ValueError, "Playtest evidence"):
            runner.verify_roundtrip(self.report, self.recipe, self.root)

    def test_reopened_different_edit_fails_even_with_a_matching_recorded_hash(self):
        item = self.report["workflow_builds"][-1]
        data = bytes((0, 2, 0, 0))
        Path(item["path"]).write_bytes(data)
        item["sha256"] = hashlib.sha256(data).hexdigest()
        with self.assertRaisesRegex(ValueError, "identical change"):
            runner.verify_roundtrip(self.report, self.recipe, self.root)

    def test_wrong_expected_hash_and_unexpected_changed_byte_fail(self):
        recipe = copy.deepcopy(self.recipe)
        recipe["expected_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "expected hash"):
            runner.verify_roundtrip(self.report, recipe, self.root)
        recipe = copy.deepcopy(self.recipe)
        recipe["expected_rom_diff_offsets"] = [2]
        with self.assertRaisesRegex(ValueError, "unexpected ROM bytes"):
            runner.verify_roundtrip(self.report, recipe, self.root)

    def test_portable_suite_covers_available_editor_kinds_without_private_paths(self):
        suite = runner.load_suite(TOOLS / "source_suites/nuts_milk_jp.json")
        self.assertEqual(len(suite["cases"]), 19)
        self.assertEqual(
            {case["project"]["kind"] for case in suite["cases"]},
            {"graphics", "screens", "palettes", "animations", "levels", "music", "metatiles"},
        )
        self.assertTrue(any(case.get("playtest") for case in suite["cases"]))
        for case in suite["cases"]:
            self.assertNotIn("output", case)
            self.assertNotIn("project_path", case)
            self.assertRegex(case["expected_sha256"], r"^[0-9a-f]{64}$")
            self.assertNotEqual(case["expected_sha256"], suite["input_sha256"])
        self.assertEqual(len({case["id"] for case in suite["cases"]}), len(suite["cases"]))


if __name__ == "__main__":
    unittest.main()
