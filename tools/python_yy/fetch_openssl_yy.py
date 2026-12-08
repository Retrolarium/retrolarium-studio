from pathlib import Path
import json
import urllib.request
import zipfile
import shutil
import os

from yy_inputs import check_zip_paths, load_pins, require_pin, verify_sha256

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))


pins = {item["name"]: item for item in load_pins(Path(__file__).with_name("ssl-inputs.json"))}
items = []
for name, destination in (
    ("openssl-3.5.7.zip", "openssl-source"),
    ("strawberry-perl-5.40.5.1-portable.zip", "perl-build-tool"),
):
    pinned = require_pin(pins.get(name), name)
    items.append((name, pinned["url"], pinned["sha256"], destination))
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
    sha = verify_sha256(archive, expected)
    dest = root / dirname
    if not dest.exists():
        dest.mkdir()
        with zipfile.ZipFile(archive) as z:
            check_zip_paths(z, dest)
            z.extractall(dest)
    receipt.append(dict(name=name, url=url, sha256=sha, bytes=archive.stat().st_size, upstream_sha256=expected))
    print(json.dumps(receipt[-1]), flush=True)
(root / "ssl-inputs.json").write_text(json.dumps(receipt, indent=2) + "\n")
