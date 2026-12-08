"""CI-only security regressions for legacy-Python input pins and extraction."""

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1] / "tools/python_yy"
spec = importlib.util.spec_from_file_location("yy_inputs", SCRIPTS / "yy_inputs.py")
inputs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inputs)


class PythonYyInputTests(unittest.TestCase):
    def test_digest_check_remains_active_under_optimization(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "synthetic.dat"
            path.write_bytes(b"synthetic wrong input")
            code = f"import sys; sys.path.insert(0,{str(SCRIPTS)!r}); from yy_inputs import verify_sha256; verify_sha256(__import__('pathlib').Path({str(path)!r}),{'0' * 64!r})"
            result = subprocess.run(
                [sys.executable, "-I", "-O", "-c", code], capture_output=True, text=True, timeout=20
            )
            self.assertNotEqual(0, result.returncode)
            self.assertIn("SHA-256 mismatch", result.stderr)

    def test_cache_receipt_cannot_replace_repository_dependency_pins(self):
        names = json.loads((SCRIPTS / "source-dependencies.json").read_text())
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            receipts = {}
            for name in names:
                archive = root / (name + ".zip")
                with zipfile.ZipFile(archive, "w") as stream:
                    stream.writestr("synthetic/source.txt", "synthetic input, never executed")
                receipts[name] = {
                    "url": "https://example.invalid/synthetic",
                    "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                }
            (root / "source-dependencies.json").write_text(json.dumps(receipts))
            code = f"import sys,runpy; sys.path.insert(0,{str(SCRIPTS)!r}); runpy.run_path({str(SCRIPTS / 'fetch_python_yy_deps.py')!r},run_name='__main__')"
            for optimize in ([], ["-O"]):
                with self.subTest(optimize=optimize):
                    result = subprocess.run(
                        [sys.executable, *optimize, "-c", code],
                        env=dict(os.environ, PYTHON_YY_ROOT=str(root)),
                        capture_output=True,
                        text=True,
                        timeout=20,
                    )
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn("SHA-256 mismatch", result.stderr)
                    self.assertFalse((root / "Python-3.14.6").exists())

    def test_missing_repository_pin_file_and_null_digest_are_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "pins are missing"):
                inputs.load_pins(Path(temporary) / "absent.json")
        with self.assertRaisesRegex(ValueError, "pinned SHA-256"):
            inputs.require_pin({"url": "https://example.invalid/input", "sha256": None}, "synthetic")

    def test_archive_path_checks_remain_explicit(self):
        with tempfile.TemporaryDirectory() as temporary:
            for name in ("../outside", "/outside", "C:/outside", "a\\outside"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    inputs.safe_destination(Path(temporary), name)

    def test_ssl_fetch_uses_repository_pins_without_release_metadata(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("synthetic/source.txt", "synthetic source, never executed")
        raw = payload.getvalue()
        pins = [
            dict(name=name, url="https://example.invalid/" + name, sha256=hashlib.sha256(raw).hexdigest())
            for name in ("openssl-3.5.7.zip", "strawberry-perl-5.40.5.1-portable.zip")
        ]
        requested = []

        def fetch(request, **_):
            requested.append(request.full_url)
            return io.BytesIO(raw)

        with (
            tempfile.TemporaryDirectory() as temporary,
            mock.patch.dict(sys.modules, yy_inputs=inputs),
            mock.patch.object(inputs, "load_pins", return_value=pins),
            mock.patch.dict(os.environ, PYTHON_YY_ROOT=temporary),
            mock.patch("urllib.request.urlopen", side_effect=fetch),
        ):
            runpy.run_path(str(SCRIPTS / "fetch_openssl_yy.py"), run_name="__main__")
        self.assertEqual([item["url"] for item in pins], requested)
