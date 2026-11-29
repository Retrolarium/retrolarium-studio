"""Local workflow coordinator contracts using synthetic reports only."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "tools/gui_regression"
sys.path.insert(0, str(FOLDER))
try:
    spec = importlib.util.spec_from_file_location("gui_workflow_batch", FOLDER / "run_workflows.py")
    batch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(batch)
finally:
    sys.path.pop(0)


class GuiWorkflowBatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.path = self.folder / "attempt/report.json"
        self.path.parent.mkdir()
        self.case = dict(id="fixture", expected_sha256="a" * 64, source=dict(repository="sample", commit="b" * 40))
        self.report = dict(status="PASS", scenario_id="fixture", actual_sha256="a" * 64, workflow_verified=True)

    def result(self, exit_code=0):
        self.path.write_text(json.dumps(self.report))
        return batch.attempt_result(self.case, 1, self.folder, exit_code)

    def test_approved_child_must_have_matching_exit_and_evidence(self):
        self.assertEqual("PASS", self.result()["status"])
        self.assertEqual("FAIL", self.result(3)["status"])

    def test_missing_child_report_is_failure(self):
        self.assertEqual("FAIL", batch.attempt_result(self.case, 1, self.folder, 0)["status"])

    def test_wrong_baseline_or_scenario_or_missing_verification_is_failure(self):
        for key, value in (("actual_sha256", "c" * 64), ("scenario_id", "other"), ("workflow_verified", False)):
            with self.subTest(key=key):
                old = self.report[key]
                self.report[key] = value
                self.assertEqual("FAIL", self.result()["status"])
                self.report[key] = old

    def test_candidate_is_pending_never_pass(self):
        self.case["expected_sha256"] = None
        self.assertEqual("FAIL", self.result()["status"])
        self.report["status"] = "BASELINE_PENDING"
        self.assertEqual("BASELINE_PENDING", self.result(3)["status"])

    def test_missing_input_remains_explicit(self):
        self.report = dict(status="MISSING_INPUT", stop_reason="Exact revision not found")
        self.assertEqual("MISSING_INPUT", self.result(2)["status"])

    def test_offline_source_archive_is_selected_from_exact_source_pin(self):
        args = argparse.Namespace(
            roms=self.folder, studio=self.folder, kit=self.folder, timeout=10, source_archives=self.folder
        )
        with self.assertRaisesRegex(ValueError, "Missing explicit pinned source archive"):
            batch.child_command(args, Path("case.json"), self.case, self.folder)
        archive = self.folder / ("sample-" + "b" * 40 + ".zip")
        archive.write_bytes(b"synthetic archive path fixture")
        command = batch.child_command(args, Path("case.json"), self.case, self.folder)
        self.assertEqual(str(archive.resolve()), command[command.index("--source-archive") + 1])

    def test_unknown_selection_cannot_silently_drop_cases(self):
        matrix = dict(revisions=[dict(game="sample", checks={"export_apply_ips": dict(scenario="fixture.json")})])
        recipe = dict(id="fixture", game="sample")
        with mock.patch.object(batch.run, "load_scenario", return_value=recipe):
            self.assertEqual(1, len(batch.select_cases(self.folder / "matrix.json", matrix, ["fixture"], [], [])))
            for identifiers, checks, games in ((["wrong"], [], []), ([], ["wrong"], []), ([], [], ["wrong"])):
                with self.subTest(identifiers=identifiers, checks=checks, games=games), self.assertRaises(ValueError):
                    batch.select_cases(self.folder / "matrix.json", matrix, identifiers, checks, games)


if __name__ == "__main__":
    unittest.main()
