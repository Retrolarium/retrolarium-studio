import os
from pathlib import Path
import urllib.request
import zipfile
import io
import hashlib
import json

from yy_inputs import load_pins, require_pin, safe_destination, verify_sha256

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
deps = ["zlib-ng-2.2.4", "bzip2-1.0.8", "xz-5.2.5", "mpdecimal-4.0.0", "sqlite-3.50.4.0", "zstd-1.5.7"]
receipts = {}
expected_file = Path(__file__).with_name("source-dependencies.json")
expected = load_pins(expected_file)
for name in deps:
    require_pin(expected.get(name), name)
for name in deps:
    target = root / "Python-3.14.6/externals" / name
    archive = root / (name + ".zip")
    url = expected[name]["url"]
    if not archive.exists():
        with urllib.request.urlopen(url, timeout=120) as r:
            archive.write_bytes(r.read())
    data = archive.read_bytes()
    receipts[name] = {"url": url, "sha256": hashlib.sha256(data).hexdigest()}
    verify_sha256(archive, expected[name]["sha256"])
    if not target.exists():
        target.mkdir(parents=True)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for member in z.infolist():
                relative = Path(*Path(member.filename).parts[1:])
                if not relative.parts:
                    continue
                output = safe_destination(target, relative.as_posix())
                if member.is_dir():
                    output.mkdir(parents=True, exist_ok=True)
                else:
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_bytes(z.read(member))
    print(name, "READY", flush=True)
(root / "source-dependencies.json").write_text(json.dumps(receipts, indent=2) + "\n")
