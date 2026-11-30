import os
from pathlib import Path
import urllib.request
import zipfile
import io
import hashlib
import json

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
deps = ["zlib-ng-2.2.4", "bzip2-1.0.8", "xz-5.2.5", "mpdecimal-4.0.0", "sqlite-3.50.4.0", "zstd-1.5.7"]
receipts = {}
expected_file = root / "source-dependencies.json"
if not expected_file.exists():
    expected_file = Path(__file__).resolve().parent.parent / "source-dependencies.json"
expected = json.loads(expected_file.read_text()) if expected_file.exists() else {}
for name in deps:
    target = root / "Python-3.14.6/externals" / name
    archive = root / (name + ".zip")
    url = "https://codeload.github.com/python/cpython-source-deps/zip/refs/tags/" + name
    if not archive.exists():
        with urllib.request.urlopen(url, timeout=120) as r:
            archive.write_bytes(r.read())
    data = archive.read_bytes()
    receipts[name] = {"url": url, "sha256": hashlib.sha256(data).hexdigest()}
    if name in expected:
        assert receipts[name]["sha256"] == expected[name]["sha256"], name
    if not target.exists():
        target.mkdir(parents=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for member in z.infolist():
                relative = Path(*Path(member.filename).parts[1:])
                if not relative.parts:
                    continue
                output = target / relative
                assert output.resolve().is_relative_to(target.resolve())
                if member.is_dir():
                    output.mkdir(parents=True, exist_ok=True)
                else:
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_bytes(z.read(member))
    print(name, "READY", flush=True)
(root / "source-dependencies.json").write_text(json.dumps(receipts, indent=2) + "\n")
