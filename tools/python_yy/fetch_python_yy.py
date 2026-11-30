import os
from pathlib import Path
import urllib.request
import json
import hashlib
import tarfile
import zipfile

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
root.mkdir(parents=True, exist_ok=True)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Retrolarium-local-build"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


meta = json.loads(get("https://api.github.com/repos/Chuyu-Team/YY-Thunks/releases/tags/v1.2.3"))
(root / "yy-release.json").write_text(json.dumps(meta, indent=2))
print(
    json.dumps(
        {
            "yy_tag": meta["tag_name"],
            "assets": [{k: a[k] for k in ["name", "size", "browser_download_url"]} for a in meta["assets"]],
        }
    ),
    flush=True,
)
archive = root / "Python-3.14.6.tgz"
if not archive.exists():
    archive.write_bytes(get("https://www.python.org/ftp/python/3.14.6/Python-3.14.6.tgz"))
assert (
    hashlib.sha256(archive.read_bytes()).hexdigest()
    == "74d0d71d0600e477651a077101d6e62d1e2e69b8e992ba18c993dd643b7ba222"
)
print("CPython source SHA256", hashlib.sha256(archive.read_bytes()).hexdigest(), flush=True)
target = root / "Python-3.14.6"
if not target.exists():
    with tarfile.open(archive) as t:
        t.extractall(root, filter="data")
for a in meta["assets"]:
    if "Objs" in a["name"] and a["name"].endswith(".zip"):
        path = root / a["name"]
        if not path.exists():
            path.write_bytes(get(a["browser_download_url"]))
        assert (
            hashlib.sha256(path.read_bytes()).hexdigest()
            == "4dc68ec8784e0afed7284e4393aec672873608161c3a5ae52faf618875d95b81"
        )
        print("YY archive", path.name, hashlib.sha256(path.read_bytes()).hexdigest(), flush=True)
        if not (root / "yy/objs/x86/YY_Thunks_for_WinXP.obj").exists():
            with zipfile.ZipFile(path) as z:
                assert all(
                    (root / "yy" / item.filename).resolve().is_relative_to((root / "yy").resolve())
                    for item in z.infolist()
                )
                z.extractall(root / "yy")
print("FETCH_COMPLETE", flush=True)
