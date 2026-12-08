import os
from pathlib import Path
import subprocess
import json
import sys

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
src = root / "Python-3.14.6/PCbuild"
names = [
    "_asyncio",
    "_bz2",
    "_decimal",
    "_elementtree",
    "_lzma",
    "_multiprocessing",
    "_overlapped",
    "_queue",
    "_socket",
    "_sqlite3",
    "_uuid",
    "_wmi",
    "_zoneinfo",
    "_zstd",
    "pyexpat",
    "select",
    "unicodedata",
    "winsound",
    "python3dll",
    "pythonw",
]
if not (all((src / (name + ".vcxproj")).is_file() for name in names)):
    raise ValueError("Required build input or source patch precondition failed")
project = src / "yy-stdlib.proj"
project.write_text(
    '<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003"><ItemGroup>'
    + "".join('<SelectedProject Include="' + name + '.vcxproj" />' for name in names)
    + '</ItemGroup><Target Name="Build"><MSBuild Projects="@(SelectedProject)" Targets="Build" BuildInParallel="true" /></Target></Project>'
)
args = json.loads((root / "build-python-02-command.json").read_text())
args[1] = str(project)
args = [arg for arg in args if not arg.startswith("/bl:")]
args += ["/bl:" + str(root / "build-stdlib-01.binlog")]
(root / "build-stdlib-01-command.json").write_text(json.dumps(args, indent=2))
with (root / "build-stdlib-01.log").open("w", encoding="utf-8") as log:
    result = subprocess.run(args, cwd=src, stdout=log, stderr=subprocess.STDOUT)
print(json.dumps({"exit": result.returncode, "modules": names}), flush=True)
print("\n".join((root / "build-stdlib-01.log").read_text(encoding="utf-8", errors="replace").splitlines()[-20:]))
sys.exit(result.returncode)
