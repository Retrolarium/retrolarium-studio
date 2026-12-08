import os
from pathlib import Path
import subprocess
import shutil
import json
import hashlib

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
src = root / "Python-3.14.6"
binaries = src / "PCbuild/win32"
vc = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.37.32822")
sdk = Path(r"C:\Program Files (x86)\Windows Kits\10")
env = dict(os.environ)
env["INCLUDE"] = ";".join(
    str(p)
    for p in [
        vc / "include",
        sdk / "Include/10.0.22621.0/ucrt",
        sdk / "Include/10.0.22621.0/shared",
        sdk / "Include/10.0.22621.0/um",
    ]
)
env["LIB"] = ";".join(
    str(p) for p in [vc / "lib/x86", sdk / "Lib/10.0.22621.0/um/x86", sdk / "Lib/10.0.22621.0/ucrt/x86"]
)
env["PATH"] = str(vc / "bin/Hostx64/x86") + ";" + env["PATH"]
args = [
    str(vc / "bin/Hostx64/x86/cl.exe"),
    "/nologo",
    "/O2",
    "/MT",
    "/W4",
    str(Path(__file__).with_name("python_yy_launcher.c")),
    str(root / "yy/objs/x86/YY_Thunks_for_WinXP.obj"),
    "/link",
    "/SUBSYSTEM:CONSOLE,5.01",
    "/OUT:" + str(root / "python-yy-launcher.exe"),
]
with (root / "build-launcher.log").open("w") as log:
    result = subprocess.run(args, env=env, cwd=root, stdout=log, stderr=subprocess.STDOUT)
if not (result.returncode == 0):
    raise ValueError((root / "build-launcher.log").read_text(errors="replace")[-2000:])
dist = root / "dist-02"
dist.mkdir(exist_ok=False)
shutil.copytree(
    src / "Lib",
    dist / "Lib",
    ignore=shutil.ignore_patterns("__pycache__", "test", "tests", "idlelib", "tkinter", "ensurepip"),
)
(dist / "DLLs").mkdir()
for name in ["python.exe", "pythonw.exe", "python314.dll", "python3.dll"]:
    shutil.copyfile(binaries / name, dist / name)
for pattern in ["*.pyd", "sqlite3.dll", "libffi-8.dll"]:
    for file in binaries.glob(pattern):
        if file.name == "_wmi.pyd":
            continue
        if not (not file.name.startswith("_test")):
            raise ValueError("Required build input or source patch precondition failed")
        shutil.copyfile(file, dist / "DLLs" / file.name)
(dist / "python314._pth").write_text("Lib\nDLLs\n.\n")
shutil.copyfile(binaries / "LICENSE.txt", dist / "LICENSE-PYTHON.txt")
shutil.copyfile(root / "yy/LICENSE", dist / "LICENSE-YY-THUNKS.txt")
shutil.copyfile(root / "libffi-source/LICENSE", dist / "LICENSE-LIBFFI.txt")
shutil.copyfile(Path(__file__).with_name("python_yy_smoke.py"), dist / "smoke.py")
shutil.copyfile(root / "python-yy-launcher.exe", dist / "launcher.exe")
manifest = {
    p.relative_to(dist).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob("*") if p.is_file()
}
(dist / "files.sha256.json").write_text(json.dumps(manifest, indent=2) + "\n")
(root / "smoke-reports").mkdir(exist_ok=True)
result = subprocess.run(
    [
        str(dist / "launcher.exe"),
        str(dist / "python.exe"),
        str(dist / "smoke.py"),
        str(root / "smoke-reports/host-02.json"),
    ],
    capture_output=True,
    text=True,
    timeout=130,
)
(root / "smoke-reports/host-02-launch.json").write_text(
    json.dumps({"exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr}, indent=2) + "\n"
)
print(json.dumps({"files": len(manifest), "dist": str(dist), "host_smoke_exit": result.returncode}))
print(result.stdout[-3000:])
print(result.stderr[-1500:])
