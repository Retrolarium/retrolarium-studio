"""Combined corresponding-source patches survive either build step."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "yy_patch_inputs", Path(__file__).resolve().parents[1] / "tools/python_yy/yy_inputs.py"
)
inputs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inputs)


class PythonYYPatchTests(unittest.TestCase):
    def test_props_rebuild_keeps_both_legacy_module_patches(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            for name, relative in (
                ("pyproject.props", "PCbuild/pyproject.props"),
                ("posixmodule.c", "Modules/posixmodule.c"),
                ("_winapi.c", "Modules/_winapi.c"),
            ):
                (root / (name + ".original")).write_text("original\n")
                target = source / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("updated " + name + "\n")
            inputs.write_source_patch(root, source)
            first = (root / "python-yy.patch").read_text()
            inputs.write_source_patch(root, source)
            self.assertEqual(first, (root / "python-yy.patch").read_text())
            for name in ("PCbuild/pyproject.props", "Modules/posixmodule.c", "Modules/_winapi.c"):
                self.assertIn("+++ b/" + name, first)
