"""Positive compatibility check between the Linux writer and existing Qt payload reader."""

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


writer = module("styled_installer", "tools/windows/styled_installer.py")
release = module("styled_release", "tools/release.py")


class StyledPayloadTests(unittest.TestCase):
    def test_linux_writer_matches_the_independent_release_reader(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            app = root / "app"
            app.mkdir()
            payload = {
                "retrolarium-studio.exe": b"synthetic native artifact",
                "kit/empty.txt": b"",
                "kit/text.txt": "A normal UTF-8 resource: \u03bb".encode(),
            }
            for relative, data in payload.items():
                path = app / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            inventory = {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()}
            stub = root / "stub.exe"
            stub.write_bytes(b"synthetic stub without executable instructions\n")
            output = root / "setup.exe"
            writer.create_worker(stub, app, inventory, output, "0.3.0-rc.4")
            self.assertEqual(release.read_setup_payload(output), ("0.3.0-rc.4", inventory))
            self.assertEqual(output.read_bytes()[: stub.stat().st_size], stub.read_bytes())


if __name__ == "__main__":
    unittest.main()
