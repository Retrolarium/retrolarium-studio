"""Build the pinned native Linux freezer with LLVM (no test suite)."""

import os
import subprocess
from pathlib import Path


def build(jobs):
    src = Path("/build/python")
    out = Path("/build/python-host")
    out.mkdir(exist_ok=True)
    env = dict(
        os.environ,
        PATH="/opt/llvm-21/bin:" + os.environ["PATH"],
        CC="clang",
        CXX="clang++",
        AR="llvm-ar",
        RANLIB="llvm-ranlib",
        LDFLAGS="-fuse-ld=lld",
    )
    if not (out / "Makefile").exists():
        (out / "Modules").mkdir(exist_ok=True)
        (out / "Modules/Setup.local").write_text("*disabled*\n_tkinter\n")
        subprocess.run(
            [str(src / "configure"), "--without-ensurepip", "--disable-test-modules"], cwd=out, env=env, check=True
        )
    subprocess.run(["make", "-j" + str(jobs)], cwd=out, env=env, check=True)
    subprocess.run([str(out / "python"), "-c", "import sys; print(sys.version)"], cwd=out, env=env, check=True)
