import os
from pathlib import Path
import subprocess
import shutil
import sys

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
src = root / "libffi-source"
target = root / "Python-3.14.6/externals/libffi-3.4.4/win32"
out = root / "libffi-yy-build"
out.mkdir(exist_ok=True)
vc = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.37.32822")
sdk = Path(r"C:\Program Files (x86)\Windows Kits\10")
env = dict(os.environ)
env["INCLUDE"] = ";".join(
    map(
        str,
        [
            vc / "include",
            sdk / "Include/10.0.22621.0/ucrt",
            sdk / "Include/10.0.22621.0/shared",
            sdk / "Include/10.0.22621.0/um",
        ],
    )
)
env["LIB"] = ";".join(map(str, [vc / "lib/x86", sdk / "Lib/10.0.22621.0/um/x86", sdk / "Lib/10.0.22621.0/ucrt/x86"]))
env["PATH"] = str(vc / "bin/Hostx64/x86") + ";" + env["PATH"]
cl = str(vc / "bin/Hostx64/x86/cl.exe")
inc = ["/I" + str(p) for p in [target / "include", src / "include", src / "src/x86"]]
flags = ["/nologo", "/MT", "/O2", "/DFFI_BUILDING_DLL", "/D_CRT_SECURE_NO_WARNINGS", *inc]
log = (root / "build-libffi-yy.log").open("w", buffering=1)


def run(args, stdout=None):
    log.write("COMMAND " + subprocess.list2cmdline(args) + "\n")
    p = subprocess.run(args, cwd=out, env=env, stdout=stdout or log, stderr=log)
    if p.returncode:
        raise RuntimeError("command exit " + str(p.returncode))


try:
    assembly = out / "sysv.asm"
    with assembly.open("w") as f:
        run([cl, "/EP", "/TC", *flags, str(src / "src/x86/sysv_intel.S")], stdout=f)
    run([str(vc / "bin/Hostx64/x86/ml.exe"), "/nologo", "/c", "/coff", "/safeseh", "/Fosysv.obj", str(assembly)])
    names = ["prep_cif", "types", "raw_api", "java_raw_api", "closures", "tramp"]
    files = [src / "src" / (n + ".c") for n in names] + [src / "src/x86/ffi.c"]
    run([cl, "/c", *flags, *map(str, files)])
    objects = [str(out / (n + ".obj")) for n in names + ["ffi", "sysv"]]
    run(
        [
            str(vc / "bin/Hostx64/x86/link.exe"),
            "/nologo",
            "/DLL",
            "/MACHINE:X86",
            "/SUBSYSTEM:WINDOWS,5.01",
            "/ENTRY:DllMainCRTStartupForYY_Thunks",
            "/alternatename:_YY_ThunksOriginalDllMainCRTStartup@12=__DllMainCRTStartup@12",
            "/OUT:" + str(out / "libffi-8.dll"),
            "/IMPLIB:" + str(out / "libffi-8.lib"),
            *objects,
            str(root / "yy/objs/x86/YY_Thunks_for_WinXP.obj"),
            "kernel32.lib",
            "advapi32.lib",
            "ole32.lib",
        ]
    )
    for name in ["libffi-8.dll", "libffi-8.lib"]:
        backup = root / ("official-" + name)
        if not backup.exists():
            shutil.copyfile(target / name, backup)
        shutil.copyfile(out / name, target / name)
    print("LIBFFI_YY_BUILD_PASS")
except Exception as e:
    log.flush()
    print(str(e))
    print("\n".join((root / "build-libffi-yy.log").read_text(errors="replace").splitlines()[-22:]))
    sys.exit(1)
finally:
    log.close()
