"""Synthetic functional checks for public operation-only GUI recipes."""

import copy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


recipe = load("gui_recipe_functions", ROOT / "tools/gui_regression/recipe.py")
guard = load("gui_recipe_data_guard", ROOT / "tools/check_gui_recipe_data.py")
runner = load("gui_recipe_runner", ROOT / "tools/gui_regression/run.py")


class GuiRecipeTests(unittest.TestCase):
    def test_text_and_encoded_transformations_preserve_unselected_content(self):
        state = {"cells": [["ABC", "01 02 03"]]}
        edit = {
            "operation": "table-cell",
            "row": 0,
            "column": 0,
            "new_transform": {"kind": "text-codepoint-delta", "index": 1, "delta": 1},
            "state_changes": [
                {"path": ["cells", "0", "1"], "new_transform": {"kind": "hex-byte-delta", "index": 0, "delta": 2}}
            ],
        }
        original = copy.deepcopy(edit)
        result = recipe.resolve(edit, state)
        self.assertEqual("ABC", result["old"])
        self.assertEqual("ACC", result["new"])
        self.assertEqual("03 02 03", result["state_changes"][0]["new"])
        self.assertEqual(original, edit)
        self.assertEqual(result, recipe.resolve(result, state))

    def test_numeric_precondition_is_read_from_the_opened_input(self):
        edit = dict(operation="map-toolbar-cell", x=0, y=0, new=3)
        self.assertEqual(2, recipe.resolve(edit, {"cells": [[2, 1]]})["old"])
        self.assertNotIn("old", edit)

    def test_migration_retains_reviewed_image_hashes_and_removes_original_values(self):
        legacy = {
            "input_sha256": "a" * 64,
            "expected_sha256": "b" * 64,
            "project": {"kind": "text"},
            "edit": {"operation": "table-cell", "row": 0, "column": 0, "old": "ABC", "new": "ACC"},
            "baseline": {"rom_differences": [{"offset": 4, "before": 1, "after": 2}]},
        }
        public = recipe.public_scenario(legacy)
        self.assertEqual(legacy["input_sha256"], public["input_sha256"])
        self.assertEqual(legacy["expected_sha256"], public["expected_sha256"])
        self.assertEqual([{"offset": 4}], public["baseline"]["rom_differences"])
        self.assertFalse(guard.problems(public))
        self.assertEqual(public, recipe.public_scenario(public))
        self.assertEqual("ACC", recipe.resolve(public["edit"], {"cells": [["ABC"]]})["new"])

    def test_public_guard_rejects_old_values_and_encoded_fragments(self):
        self.assertTrue(guard.problems({"edit": {"old": "synthetic original", "new": "synthetic edit"}}))
        self.assertTrue(guard.problems({"baseline": {"rom_affected_range": {"before_sha256": "a" * 64}}}))
        self.assertTrue(guard.problems({"new": "01 02 03 04 05 06 07 08 09"}))

    def test_invalid_transformation_cannot_produce_a_recipe(self):
        for instruction in (
            {"kind": "text-codepoint-delta", "index": 0, "delta": 0},
            {"kind": "text-codepoint-delta", "index": 9, "delta": 1},
            {"kind": "text-codepoint-delta", "index": 0, "delta": 1, "original": "ABC"},
        ):
            with self.subTest(instruction=instruction), self.assertRaises(ValueError):
                recipe.transform("ABC", instruction)

    def test_all_public_recipes_remain_valid_without_original_values(self):
        scenarios = 0
        for path in (ROOT / "tools/gui_regression").rglob("*.json"):
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([], guard.problems(document), str(path))
            self.assertEqual(document, recipe.public_scenario(document), str(path))
            if document.get("schema") == "retrolarium.gui-regression":
                runner.validate_scenario(document)
                scenarios += 1
        self.assertGreater(scenarios, 300)
