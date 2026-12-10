"""Build static OpenSSL C libraries with Linux Clang using upstream source lists."""

import json
import subprocess
from msvc import run


def build(c):
    from runtime import unzip

    root = c.root
    source = root / "openssl"
    unzip("openssl-3.5.7.zip", source)
    output = root / "openssl-static"
    output.mkdir(exist_ok=True)
    target = "VC-WIN32" if c.arch == "x86" else "VC-WIN64A"
    custom = source / "Configurations/99-llvm-linux.conf"
    flags = ["no-shared", "no-module", "no-asm", "no-uplink", "no-tests", "no-apps", "no-docs"]
    wanted = (
        "# Configure arguments: "
        + json.dumps(flags)
        + "\n"
        + '''my %targets = (
 "VC-LLVM-LINUX" => {
   inherit_from => [ "'''
        + target
        + """" ],
   perl_platform => "mingw",
   build_scheme => [ "unified", "unix" ],
   build_file => "Makefile",
   CC => "/opt/llvm-21/bin/clang-cl",
   cflags => "/MT",
   CFLAGS => "/O2 /utf-8 /Brepro",
 },
);
"""
    )
    if not custom.exists() or custom.read_text() != wanted or not (output / "Makefile").exists():
        custom.write_text(wanted)
        run("perl", source / "Configure", "VC-LLVM-LINUX", *flags, cwd=output)
    run("make", "-j" + str(c.jobs), "build_generated", cwd=output)
    code = 'use JSON::PP; use lib "."; use configdata; print JSON::PP->new->canonical->allow_unknown->encode({unified=>\\%configdata::unified_info,config=>\\%configdata::config,target=>\\%configdata::target});'
    data = json.loads(subprocess.check_output(["perl", "-e", code], cwd=output))
    (output / "llvm-inputs.json").write_text(json.dumps(data, indent=2) + "\n")
    u = data["unified"]
    config = data["config"]
    t = data["target"]
    generated = [
        name
        for name in u.get("generate", {})
        if name.endswith((".c", ".h")) and name.startswith(("crypto/", "providers/", "include/"))
    ]
    run("make", "-j" + str(c.jobs), *generated, cwd=output)
    common = t["defines"] + t.get("lib_defines", []) + config.get("lib_defines", []) + config.get("CPPDEFINES", [])
    # Windows defaults remain absolute; package TLS uses its explicit CA bundle.
    common += [
        'OPENSSLDIR="C:/Program Files/Common Files/SSL"',
        'ENGINESDIR="C:/Program Files/Common Files/SSL/engines-3"',
        'MODULESDIR="C:/Program Files/Common Files/SSL/ossl-modules"',
    ]
    results = {}
    for lib in ["libcrypto", "libssl"]:
        tasks = []
        visited = set()

        def walk(node, ancestors):
            if node in visited:
                return
            visited.add(node)
            if node.endswith(".c"):
                includes = []
                defines = list(common)
                for parent in ancestors:
                    includes += [(output / p).resolve() for p in u.get("includes", {}).get(parent, [])]
                    defines += u.get("defines", {}).get(parent, [])
                tasks.append(((output / node).resolve(), includes, defines, []))
                return
            for child in u.get("sources", {}).get(node, []):
                walk(child, ancestors + [node])
            for child in u.get("depends", {}).get(node, []):
                if child.endswith(".a"):
                    walk(child, ancestors + [node])

        walk(lib, [])
        if not tasks:
            raise RuntimeError("No sources for " + lib)
        objects = c.compile("openssl-" + lib, tasks)
        results[lib] = c.archive(root / "python-out" / (lib + ".lib"), objects)
        print("OPENSSL STATIC LLVM", lib, len(objects), "objects", flush=True)
    headers = [output / "include", source / "include"]
    return results, headers
