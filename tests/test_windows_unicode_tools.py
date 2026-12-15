"""Run with Studio's installed python/python.exe. No game inputs are needed."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class WindowsUnicodeToolsTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows package")
    def test_assemble_in_unicode_directory(self):
        app = Path(sys.executable).resolve().parents[1]
        if not (app / "kit/rltool.py").is_file():
            self.skipTest("Run with the packaged interpreter")
        host = "windows-x86" if sys.maxsize < 2**32 else "windows-x86_64"
        tools = app / "kit/retrolarium_kit/core/toolchains/payloads" / host
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "Мой тест Café 日本語"
            for name in ("asl", "p2bin"):
                shutil.copytree(tools / name, root / name)
            source = root / "пример.asm"
            obj = root / "résultat.p"
            binary = root / "結果.bin"
            source.write_text("    cpu Z80\n    org 0\n    db 1,2,3\n", encoding="ascii")
            subprocess.run([root / "asl/asl.exe", "-o", obj, source], cwd=root, check=True, timeout=30)
            subprocess.run([root / "p2bin/p2bin.exe", obj, binary], cwd=root, check=True, timeout=30)
            self.assertEqual(binary.read_bytes(), bytes([1, 2, 3]))


if __name__ == "__main__":
    unittest.main()
