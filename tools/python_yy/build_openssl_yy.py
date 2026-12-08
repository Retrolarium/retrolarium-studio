from pathlib import Path
import os
import subprocess
import json
import sys
import shutil

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
src = root / "openssl-source/cpython-source-deps-openssl-3.5.7"
out = root / "openssl-yy-build"
out.mkdir(exist_ok=True)
vc = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.37.32822")
sdk = Path(r"C:\Program Files (x86)\Windows Kits\10")
perlroot = root / "perl-build-tool"
perl = perlroot / "perl/bin/perl.exe"
if not (perl.is_file()):
    raise ValueError(perl)
env = dict(os.environ)
for key in ["LC_ALL", "LC_CTYPE", "LANG"]:
    env[key] = "C"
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
env["PATH"] = (
    ";".join(
        map(str, [vc / "bin/Hostx64/x86", sdk / "bin/10.0.22621.0/x86", perlroot / "perl/bin", perlroot / "c/bin"])
    )
    + ";"
    + env["PATH"]
)
obj = (root / "yy/objs/x86/YY_Thunks_for_WinXP.obj").as_posix()
config = """my %targets = (
    "VC-WIN32-YY" => {
        inherit_from => [ "VC-WIN32" ],
        cflags => add("/MT"),
        shared_ldflag => add("/SUBSYSTEM:WINDOWS,5.01 /ENTRY:DllMainCRTStartupForYY_Thunks /alternatename:_YY_ThunksOriginalDllMainCRTStartup@12=__DllMainCRTStartup@12"),
        ex_libs => add("OBJECT"),
    },
);
""".replace("OBJECT", obj)
(src / "Configurations/99-yy-local.conf").write_text(config)
commands = [
    [
        str(perl),
        str(src / "Configure"),
        "VC-WIN32-YY",
        "shared",
        "no-asm",
        "no-uplink",
        "no-tests",
        "no-apps",
        "no-docs",
    ],
    [str(vc / "bin/Hostx64/x86/nmake.exe"), "/nologo", "build_libs"],
]
(root / "openssl-yy-commands.json").write_text(json.dumps(commands, indent=2) + "\n")
with (root / "build-openssl-yy.log").open("w", encoding="utf-8", buffering=1) as log:
    for cmd in commands:
        print("RUN " + cmd[-1], flush=True)
        log.write("COMMAND " + subprocess.list2cmdline(cmd) + "\n")
        p = subprocess.run(cmd, cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT)
        if p.returncode:
            print("\n".join((root / "build-openssl-yy.log").read_text(errors="replace").splitlines()[-25:]))
            sys.exit(p.returncode)
target = root / "openssl-yy-output"
target.mkdir(exist_ok=True)
for name in ["libcrypto.lib", "libssl.lib", "libcrypto-3.dll", "libssl-3.dll", "libcrypto-3.pdb", "libssl-3.pdb"]:
    shutil.copyfile(out / name, target / name)
headers = target / "include/openssl"
headers.mkdir(parents=True, exist_ok=True)
for folder in [src / "include/openssl", out / "include/openssl"]:
    for p in folder.glob("*.h"):
        shutil.copyfile(p, headers / p.name)
shutil.copyfile(src / "LICENSE.txt", target / "LICENSE.txt")
print("OPENSSL_YY_BUILD_PASS", flush=True)
