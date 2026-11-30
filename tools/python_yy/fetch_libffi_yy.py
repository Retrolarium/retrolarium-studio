import os
from pathlib import Path
import urllib.request
import zipfile
import hashlib

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
items = [
    (
        "libffi-3.4.4-bin.zip",
        "https://codeload.github.com/python/cpython-bin-deps/zip/refs/tags/libffi-3.4.4",
        root / "Python-3.14.6/externals/libffi-3.4.4",
        "681c0e6306b4bcb54ecce8305f67ca88ab03be922b6c4dcfd18240ad46e357d8",
    ),
    (
        "libffi-3.4.4-src.zip",
        "https://codeload.github.com/python/cpython-source-deps/zip/refs/tags/libffi-3.4.4",
        root / "libffi-source",
        "952ebc3eefca445c2a8620d93122fee40993698014843d52a978d81c2889a024",
    ),
]
for name, url, target, expected in items:
    p = root / name
    if not p.exists():
        with urllib.request.urlopen(url, timeout=120) as r:
            p.write_bytes(r.read())
    assert hashlib.sha256(p.read_bytes()).hexdigest() == expected, name
    if target.exists():
        continue
    with zipfile.ZipFile(p) as z:
        for i in z.infolist():
            rel = Path(*Path(i.filename).parts[1:])
            if not rel.parts:
                continue
            out = target / rel
            assert out.resolve().is_relative_to(target.resolve())
            if i.is_dir():
                out.mkdir(parents=True, exist_ok=True)
            else:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(i))
print("Pinned libffi source and generated Windows headers ready")
