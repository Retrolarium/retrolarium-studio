from pathlib import Path
import shutil
import json
import hashlib
import subprocess
import os

from yy_inputs import safe_destination, verify_sha256

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
old = root / "dist-02"
dist = root / "dist-03"
dist.mkdir(exist_ok=False)
for relative, sha in json.loads((old / "files.sha256.json").read_text()).items():
    source = safe_destination(old, relative)
    verify_sha256(source, sha)
    target = safe_destination(dist, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
binary = root / "Python-3.14.6/PCbuild/win32"
for name in ["python.exe", "pythonw.exe", "python314.dll", "python3.dll"]:
    shutil.copyfile(binary / name, dist / name)
for name in ["_ssl.pyd", "_hashlib.pyd", "libcrypto-3.dll", "libssl-3.dll"]:
    shutil.copyfile(binary / name, dist / "DLLs" / name)
for source, name in [
    (root / "openssl-yy-output/LICENSE.txt", "LICENSE-OPENSSL.txt"),
    (root / "LICENSE-CERTIFI.txt", "LICENSE-CERTIFI.txt"),
    (root / "cacert.pem", "cacert.pem"),
    (Path(__file__).with_name("python_yy_ssl_probe.py"), "ssl_probe.py"),
]:
    shutil.copyfile(source, dist / name)
if (dist / "Lib/tkinter").exists():
    raise ValueError("the private Qt runtime must not include Tkinter")
manifest = {
    p.relative_to(dist).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in dist.rglob("*")
    if p.is_file() and p.name != "files.sha256.json"
}
(dist / "files.sha256.json").write_text(json.dumps(manifest, indent=2) + "\n")
reports = root / "ssl-kit-reports"
reports.mkdir(exist_ok=True)
for script, name in [("smoke.py", "host-smoke"), ("ssl_probe.py", "host-ssl")]:
    p = subprocess.run(
        [str(dist / "launcher.exe"), str(dist / "python.exe"), str(dist / script), str(reports / (name + ".json"))],
        capture_output=True,
        text=True,
        timeout=130,
    )
    (reports / (name + "-launch.json")).write_text(
        json.dumps({"exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr}, indent=2) + "\n"
    )
    print(name + " " + str(p.returncode) + " " + p.stdout[-2000:] + " " + p.stderr[-1000:], flush=True)
print(json.dumps({"dist": str(dist), "files": len(manifest)}))
