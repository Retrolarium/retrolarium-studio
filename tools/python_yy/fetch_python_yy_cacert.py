from pathlib import Path
import urllib.request
import json
import hashlib
import zipfile
import os

from yy_inputs import safe_destination

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))


def get(url):
    with urllib.request.urlopen(url, timeout=90) as r:
        return r.read()


meta = json.loads(get("https://pypi.org/pypi/certifi/2026.11.20/json"))
wheel = next(x for x in meta["urls"] if x["filename"].endswith(".whl"))
payload = get(wheel["url"])
sha = hashlib.sha256(payload).hexdigest()
if sha != wheel["digests"]["sha256"] or sha != "7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f":
    raise ValueError("certifi wheel differs from its pinned SHA-256")
path = safe_destination(root, wheel["filename"])
path.write_bytes(payload)
with zipfile.ZipFile(path) as z:
    pem = z.read("certifi/cacert.pem")
    license = z.read(next(n for n in z.namelist() if n.endswith("licenses/LICENSE")))
(root / "cacert.pem").write_bytes(pem)
(root / "LICENSE-CERTIFI.txt").write_bytes(license)
receipt = {
    "version": meta["info"]["version"],
    "url": wheel["url"],
    "wheel_sha256": sha,
    "cacert_sha256": hashlib.sha256(pem).hexdigest(),
}
(root / "ca-input.json").write_text(json.dumps(receipt, indent=2) + "\n")
print(json.dumps(receipt))
