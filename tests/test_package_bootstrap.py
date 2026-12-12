"""A packaged Kit remains importable under the POSIX runtime's -I mode."""

import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    "package_bootstrap", Path(__file__).resolve().parents[1] / "tools/package_bootstrap.py"
)
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


class PackagedKitEntryTests(unittest.TestCase):
    def test_isolated_python_uses_the_flat_package(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "retrolarium_kit"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "cli.py").write_text('def main():\n    print("packaged-kit-ready")\n    return 0\n')
            bootstrap.write_kit_entrypoint(root)
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(root / "rltool.py")],
                cwd=root.parent,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "packaged-kit-ready")


if __name__ == "__main__":
    unittest.main()
