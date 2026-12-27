"""ROM-free workflow declaration and accounting checks; no native GUI is launched."""

import copy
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
    spec = importlib.util.spec_from_file_location("gui_workflow_matrix", FOLDER / "workflow_matrix.py")
    matrix_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(matrix_module)
finally:
    sys.path.pop(0)


class GuiWorkflowMatrixTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.path = self.folder / "coverage.json"
        self.catalog = json.loads(
            (ROOT.parent / "retrolarium-kit/src/retrolarium_kit/core/profiles/repositories.json").read_text()
        )
        self.public_path = FOLDER / "workflows/coverage.json"
        public = json.loads(self.public_path.read_text())
        self.row = copy.deepcopy(
            next(row for row in public["revisions"] if (row["game"], row["revision"]) == ("smb1", "ju"))
        )
        source = copy.deepcopy(self.catalog["games"]["smb1"])
        source["revisions"] = [revision for revision in source["revisions"] if revision["id"] == "ju"]
        self.small_catalog = {"games": {"smb1": source}}
        self.matrix = dict(
            schema=public["schema"], schema_version=1, checks=list(matrix_module.CHECKS), revisions=[self.row]
        )
        for entry in self.row["checks"].values():
            if entry.get("scenario"):
                name = entry["scenario"]
                (self.folder / name).write_bytes((self.public_path.parent / name).read_bytes())

    def load(self):
        self.path.write_text(json.dumps(self.matrix))
        return matrix_module.load_matrix(self.path, self.small_catalog)

    def test_public_matrix_keeps_every_catalog_revision_and_check(self):
        matrix = matrix_module.load_matrix(self.public_path, self.catalog)
        self.assertEqual(
            sum(len(game["revisions"]) for game in self.catalog["games"].values()), len(matrix["revisions"])
        )
        nuts = next(r for r in matrix["revisions"] if (r["game"], r["revision"]) == ("nuts-milk", "jp"))
        self.assertEqual(
            {key for key, entry in nuts["checks"].items() if "not_applicable" in entry},
            {"editor_copy_paste_map_object", "editor_reorder_animation_frames", "editor_change_note_duration"},
        )
        for row in matrix["revisions"]:
            self.assertEqual(set(matrix_module.CHECKS), set(row["checks"]))

    def test_new_catalog_revision_requires_coverage(self):
        self.small_catalog["games"]["smb1"]["revisions"].append(dict(id="new", sha256="a" * 64))
        with self.assertRaisesRegex(ValueError, "every catalog revision"):
            self.load()

    def test_duplicate_revision_cannot_replace_another(self):
        self.matrix["revisions"].append(copy.deepcopy(self.row))
        with self.assertRaisesRegex(ValueError, "every catalog revision"):
            self.load()

    def test_dropped_global_check_is_rejected(self):
        self.matrix["checks"].pop()
        with self.assertRaisesRegex(ValueError, "every required check"):
            self.load()

    def test_dropped_revision_check_is_rejected(self):
        self.row["checks"].pop("export_apply_ips")
        with self.assertRaisesRegex(ValueError, "every required check"):
            self.load()

    def test_changed_catalog_source_or_input_requires_new_recipe(self):
        for key, value in (("input_sha256", "a" * 64), ("source", {"commit": "b" * 40})):
            with self.subTest(key=key):
                before = self.row[key]
                self.row[key] = value
                with self.assertRaisesRegex(ValueError, "current catalog"):
                    self.load()
                self.row[key] = before

    def test_report_status_cannot_be_committed_in_declaration(self):
        self.row["checks"]["export_apply_ips"]["status"] = "PASS"
        with self.assertRaisesRegex(ValueError, "runtime results"):
            self.load()

    def test_wrong_workflow_cannot_substitute_for_a_check(self):
        self.row["checks"]["export_apply_ips"]["scenario"] = self.row["checks"]["unmodified_build_and_edit_undo_build"][
            "scenario"
        ]
        with self.assertRaisesRegex(ValueError, "different workflow"):
            self.load()

    def test_recipe_from_another_revision_is_rejected(self):
        entry = self.row["checks"]["export_apply_ips"]
        path = self.folder / entry["scenario"]
        recipe = json.loads(path.read_text())
        recipe["revision"] = "another"
        path.write_text(json.dumps(recipe))
        with self.assertRaisesRegex(ValueError, "another exact revision"):
            self.load()

    def decision(self):
        name = "src/shell/main_window.hpp"
        return dict(
            reviewed=True,
            reason="Synthetic capability decision for accounting tests only",
            source_evidence=[dict(file=name, sha256=matrix_module.source_digest(ROOT / name))],
        )

    def test_common_workflow_cannot_be_not_applicable(self):
        self.row["checks"]["export_apply_ips"] = dict(not_applicable=self.decision())
        with self.assertRaisesRegex(ValueError, "Common workflows"):
            self.load()

    def test_not_applicable_requires_review_and_current_source_proof(self):
        for change in (dict(reviewed=False), dict(source_evidence=[]), dict(reason="")):
            with self.subTest(change=change):
                decision = self.decision()
                decision.update(change)
                with self.assertRaises(ValueError):
                    matrix_module.validate_not_applicable("editor_copy_paste_map_object", decision)
        decision = self.decision()
        decision["source_evidence"][0]["sha256"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "needs review"):
            matrix_module.validate_not_applicable("editor_copy_paste_map_object", decision)

    def test_pending_cells_remain_visible_even_if_every_recipe_has_three_passes(self):
        self.row["checks"]["editor_change_note_duration"] = dict(scenario=None)
        with mock.patch.object(matrix_module.inventory, "clean_passes", return_value=["a", "b", "c"]):
            result = matrix_module.audit(self.path, self.load(), {self.row["input_sha256"]: ["local-input"]}, [])
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual("NOT_IMPLEMENTED", result["revisions"][0]["checks"]["editor_change_note_duration"]["status"])

    def test_two_passes_do_not_complete_a_check(self):
        with mock.patch.object(matrix_module.inventory, "clean_passes", return_value=["a", "b"]):
            result = matrix_module.audit(self.path, self.load(), {self.row["input_sha256"]: ["local-input"]}, [])
        self.assertEqual("RUNS_REQUIRED", result["revisions"][0]["checks"]["export_apply_ips"]["status"])

    def test_not_applicable_is_not_a_runtime_pass(self):
        self.row["checks"]["editor_copy_paste_map_object"] = dict(not_applicable=self.decision())
        result = matrix_module.audit(self.path, self.load(), {self.row["input_sha256"]: ["local-input"]}, [])
        entry = result["revisions"][0]["checks"]["editor_copy_paste_map_object"]
        self.assertEqual("NOT_APPLICABLE", entry["status"])
        self.assertIs(False, entry["runtime_pass"])

    def test_missing_and_ambiguous_inputs_are_explicit(self):
        for matches, status in (([], "MISSING_INPUT"), (["one", "two"], "AMBIGUOUS_INPUT")):
            with self.subTest(status=status):
                result = matrix_module.audit(self.path, self.load(), {self.row["input_sha256"]: matches}, [])
                self.assertEqual(status, result["revisions"][0]["status"])


if __name__ == "__main__":
    unittest.main()
