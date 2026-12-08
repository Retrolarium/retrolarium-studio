import os
from pathlib import Path
import subprocess
import sys
import json
import difflib

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
src = root / "Python-3.14.6"
props = src / "PCbuild/pyproject.props"
backup = root / "pyproject.props.original"
if not backup.exists():
    backup.write_bytes(props.read_bytes())
text = backup.read_text(encoding="utf-8-sig")
text = text.replace(
    "<RuntimeLibrary>MultiThreadedDLL</RuntimeLibrary>", "<RuntimeLibrary>MultiThreaded</RuntimeLibrary>"
)
obj = root / "yy/objs/x86/YY_Thunks_for_WinXP.obj"
addition = f"""
  <ItemDefinitionGroup>
    <Link>
      <AdditionalDependencies>{obj};%(AdditionalDependencies)</AdditionalDependencies>
      <MinimumRequiredVersion>5.01</MinimumRequiredVersion>
      <EntryPointSymbol Condition="'$(ConfigurationType)' == 'DynamicLibrary'">DllMainCRTStartupForYY_Thunks</EntryPointSymbol>
      <AdditionalOptions Condition="'$(ConfigurationType)' == 'DynamicLibrary'">/alternatename:_YY_ThunksOriginalDllMainCRTStartup@12=__DllMainCRTStartup@12 %(AdditionalOptions)</AdditionalOptions>
    </Link>
  </ItemDefinitionGroup>
"""
text = text.replace("</Project>", addition + "</Project>")
props.write_text(text, encoding="utf-8")
(root / "python-yy.patch").write_text(
    "".join(
        difflib.unified_diff(
            backup.read_text(encoding="utf-8-sig").splitlines(True),
            text.splitlines(True),
            fromfile="a/PCbuild/pyproject.props",
            tofile="b/PCbuild/pyproject.props",
        )
    )
)
msbuild = r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\MSBuild\Current\Bin\MSBuild.exe"
project = sys.argv[1] if len(sys.argv) > 1 else "python"
if project not in ["python", "_freeze_module", "_ctypes"]:
    raise ValueError("Required build input or source patch precondition failed")
args = [
    msbuild,
    str(src / ("PCbuild/" + project + ".vcxproj")),
    "/nologo",
    "/m:4",
    "/v:minimal",
    "/p:Configuration=Release",
    "/p:Platform=Win32",
    "/p:PlatformToolset=v143",
    "/p:VCToolsVersion=14.37.32822",
    "/p:WindowsTargetPlatformVersion=10.0.22621.0",
    "/p:DefaultWindowsSDKVersion=10.0.22621.0",
    "/p:_RegistryVersion=10.0.22621.0",
    "/p:IncludeExternals=true",
    "/p:IncludeTests=false",
    "/p:KillPython=false",
    "/p:UseJIT=false",
    "/p:UseTIER2=0",
    "/p:DisableRemoteDebug=false",
    "/p:PythonForBuild=" + sys.executable,
    "/bl:" + str(root / ("build-" + project + "-02.binlog")),
]
(root / ("build-" + project + "-02-command.json")).write_text(json.dumps(args, indent=2))
with (root / ("build-" + project + "-02.log")).open("w", encoding="utf-8") as log:
    result = subprocess.run(args, cwd=src / "PCbuild", stdout=log, stderr=subprocess.STDOUT)
print(json.dumps({"build_exit": result.returncode, "log": str(root / ("build-" + project + "-02.log"))}))
print(
    "\n".join(
        (root / ("build-" + project + "-02.log")).read_text(encoding="utf-8", errors="replace").splitlines()[-18:]
    )
)
sys.exit(result.returncode)
