from pathlib import Path
import json
import subprocess
import sys
import os

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
src = root / "Python-3.14.6"
for project in ["_ssl", "_hashlib"]:
    args = json.loads((root / "build-python-02-command.json").read_text())
    args[1] = str(src / f"PCbuild/{project}.vcxproj")
    args = [x for x in args if not x.startswith("/bl:")]
    args += [
        "/p:opensslDir=" + (root / "openssl-source/cpython-source-deps-openssl-3.5.7").as_posix() + "/",
        "/p:opensslOutDir=" + (root / "openssl-yy-output").as_posix() + "/",
        "/bl:" + str(root / f"build-{project}-03.binlog"),
    ]
    (root / f"build-{project}-03-command.json").write_text(json.dumps(args, indent=2) + "\n")
    log = root / f"build-{project}-03.log"
    print("BUILD " + project, flush=True)
    with log.open("w", encoding="utf-8") as f:
        p = subprocess.run(args, cwd=src / "PCbuild", stdout=f, stderr=subprocess.STDOUT)
    print("\n".join(log.read_text(errors="replace").splitlines()[-18:]), flush=True)
    if p.returncode:
        sys.exit(p.returncode)
print("PYTHON_SSL_BUILD_PASS", flush=True)
