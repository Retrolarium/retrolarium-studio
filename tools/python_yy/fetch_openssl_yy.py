from pathlib import Path
import hashlib
import json
import urllib.request
import zipfile
import shutil
import os

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))


def get(url):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "Retrolarium-local-build"}), timeout=120
    ) as r:
        return r.read()


releases = json.loads(get("https://raw.githubusercontent.com/StrawberryPerl/strawberryperl.com/gh-pages/releases.json"))
perl = next(x for x in releases if x["version"] == "5.40.5.1" and x["archname"] == "MSWin32-x64-multi-thread")[
    "edition"
]["portable"]
items = [
    (
        "openssl-3.5.7.zip",
        "https://codeload.github.com/python/cpython-source-deps/zip/refs/tags/openssl-3.5.7",
        "5b80c242e9e3ed4cd4b0c7d2120157e97e4657129d04fc7844136745d5b6d52a",
        "openssl-source",
    ),
    ("strawberry-perl-5.40.5.1-portable.zip", perl["url"], perl["sha256"], "perl-build-tool"),
]
receipt = []
for name, url, expected, dirname in items:
    archive = root / name
    if not archive.exists():
        print("DOWNLOAD " + name, flush=True)
        with (
            urllib.request.urlopen(
                urllib.request.Request(url, headers={"User-Agent": "Retrolarium-local-build"}), timeout=120
            ) as r,
            archive.with_suffix(".partial").open("wb") as f,
        ):
            shutil.copyfileobj(r, f)
        archive.with_suffix(".partial").rename(archive)
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    if expected:
        assert sha == expected, (name, sha)
    dest = root / dirname
    if not dest.exists():
        dest.mkdir()
        with zipfile.ZipFile(archive) as z:
            assert all((dest / i.filename).resolve().is_relative_to(dest.resolve()) for i in z.infolist())
            z.extractall(dest)
    receipt.append(dict(name=name, url=url, sha256=sha, bytes=archive.stat().st_size, upstream_sha256=expected))
    print(json.dumps(receipt[-1]), flush=True)
(root / "ssl-inputs.json").write_text(json.dumps(receipt, indent=2) + "\n")
