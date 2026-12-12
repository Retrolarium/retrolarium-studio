"""Linux container worker for one architecture, invoked by build-windows.py."""

import argparse
import json
import os
from pathlib import Path
from common import prepare, yy
from msvc import Compiler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arch", choices=["x86", "x64"], required=True)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--version", required=True)
    p.add_argument("--provenance", type=Path, required=True)
    p.add_argument("--styled-installer", action="store_true")
    a = p.parse_args()
    os.environ["PATH"] = "/opt/llvm-21/bin:" + os.environ["PATH"]
    os.environ["GIT_CONFIG_COUNT"] = "1"
    os.environ["GIT_CONFIG_KEY_0"] = "safe.directory"
    os.environ["GIT_CONFIG_VALUE_0"] = "*"
    os.environ["SSL_CERT_FILE"] = "/inputs/cacert.pem"
    os.environ["GIT_SSL_CAINFO"] = "/inputs/cacert.pem"
    lock = json.loads(Path("/recipe/inputs.lock.json").read_text())
    prepare(a.arch, lock)
    yy_dll = yy(Compiler(a.arch, a.jobs), Path("/out/runtime"))
    from native import build as native

    native(a.arch, a.jobs, version=a.version)
    from host_python import build as host

    host(a.jobs)
    from runtime import main as runtime, stage as stage_runtime

    runtime(["--arch", a.arch, "--jobs", str(a.jobs)])
    stage_runtime("/out/python", yy_dll)
    from crt import extract

    extract(a.arch)
    from toolchains import build as tools

    tools(a.arch, a.jobs)
    from mame import build as mame

    mame(a.arch, a.jobs)
    from installer import build as setup

    setup(a.arch, a.jobs)
    from package import stage, installer

    app, inventory = stage(a.arch, json.loads(a.provenance.read_text()), styled=a.styled_installer)
    if a.styled_installer:
        from styled_installer import build as styled

        files = styled(a.arch, app, inventory, a.version, json.loads(Path("/out/native/artifacts.json").read_text()))
    else:
        files = installer(a.arch, app, inventory, a.version)
    Path("/out/success.json").write_text(
        json.dumps(
            {"status": "BUILT", "architecture": a.arch, "files": [str(f.relative_to(Path("/out"))) for f in files]},
            indent=2,
        )
        + "\n"
    )
    print("WINDOWS PACKAGE COMPLETE", a.arch, flush=True)


if __name__ == "__main__":
    main()
