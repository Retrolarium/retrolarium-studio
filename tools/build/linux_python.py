"""Stage a hash-pinned private Python distribution without executing it."""

import shutil
import subprocess
from posix_worker import OUT, CACHE, copy, unpack, run, sha


def relocate_shim(destination, minor):
    # Upstream's ABI3 shim names its dependency through $ORIGIN in DT_NEEDED.
    # Use the equivalent SONAME/RPATH pair that dpkg-shlibdeps understands.
    shim = destination / "lib/libpython3.so"
    library = f"libpython{minor}.so.1.0"
    original = "$ORIGIN/../lib/" + library
    needed = subprocess.check_output(["patchelf", "--print-needed", str(shim)], text=True).splitlines()
    if original not in needed:
        raise ValueError("Pinned Python ABI3 shim has an unexpected dependency")
    run("patchelf", "--replace-needed", original, library, shim)
    run("patchelf", "--set-rpath", "$ORIGIN", shim)
    needed = subprocess.check_output(["patchelf", "--print-needed", str(shim)], text=True).splitlines()
    rpath = subprocess.check_output(["patchelf", "--print-rpath", str(shim)], text=True).strip()
    if original in needed or library not in needed or rpath != "$ORIGIN":
        raise ValueError("Python ABI3 shim relocation differs")
    return {"path": "lib/libpython3.so", "needed": library, "rpath": rpath, "sha256": sha(shim)}


def stage(destination):
    import json

    inputs = json.loads((OUT / "provenance.json").read_text())["inputs"]
    record = inputs["python-linux"]
    unpack(OUT / "inputs" / record["file"], destination)
    library = destination / ("lib/python" + ".".join(record["version"].split(".")[:2]))
    copy(library / "LICENSE.txt", destination / "LICENSE.txt")
    # Keep upstream notices for all bundled dependencies, including conservative
    # notices for optional modules removed below. install_only omits this set.
    notices_source = CACHE / ("python-notices-" + inputs["python-linux-notices"]["sha256"][:16])
    unpack(OUT / "inputs" / inputs["python-linux-notices"]["file"], notices_source)
    notices = destination / "licenses"
    notices.mkdir()
    for path in sorted(notices_source.glob("LICENSE*")):
        copy(path, notices / path.name)
    copy(notices_source / "python-licenses.rst", notices / "python-licenses.rst")
    for path in (destination / "include", destination / "share", destination / "lib/pkgconfig"):
        if path.exists():
            shutil.rmtree(path)
    for name in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages"):
        path = library / name
        if path.exists():
            shutil.rmtree(path)
    (library / "site-packages").mkdir()
    for path in destination.rglob("*.a"):
        path.unlink()
    for path in library.glob("config-*"):
        shutil.rmtree(path)
    for path in (destination / "lib").iterdir():
        if path.name.lower().startswith(("tcl", "tk", "itcl", "thread", "libtcl", "libtk")):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
    for path in (library / "lib-dynload").iterdir():
        if path.name.startswith(("_tkinter", "_test", "_xxtestfuzz")):
            path.unlink()
    for path in (destination / "bin").iterdir():
        if path.name not in ("python", "python3", "python" + ".".join(record["version"].split(".")[:2])):
            path.unlink()
    for path in destination.rglob("__pycache__"):
        shutil.rmtree(path)
    copy(OUT / "inputs/cacert.pem", destination / "cacert.pem")
    copy(OUT / "inputs/certifi-LICENSE.txt", notices / "certifi-LICENSE.txt")
    launcher = destination / "python.exe"
    launcher.write_text("""#!/bin/sh
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export PYTHONDONTWRITEBYTECODE=1
export SSL_CERT_FILE="$base/cacert.pem"
exec "$base/bin/python3" -I "$@"
""")
    launcher.chmod(0o755)
    relocation = relocate_shim(destination, ".".join(record["version"].split(".")[:2]))
    return {
        "provider": record["provider"],
        "version": record["version"],
        "sha256": record["sha256"],
        "url": record["url"],
        "notices_sha256": inputs["python-linux-notices"]["sha256"],
        "tkinter_included": False,
        "relocations": [relocation],
    }
