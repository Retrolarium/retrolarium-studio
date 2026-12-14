"""Read versioned ABI requirements of every ELF shipped in a Linux package."""

import os
from pathlib import Path
import re
import subprocess


def versions(text):
    # Definitions advertise what a library provides, not what the OS must have.
    needs = text.split("Version needs section", 1)[-1] if "Version needs section" in text else ""
    result = {}
    for kind in ("GLIBC", "GLIBCXX", "CXXABI"):
        found = [tuple(map(int, item.split("."))) for item in re.findall(r"\b" + kind + r"_(\d+(?:\.\d+)+)", needs)]
        if found:
            result[kind] = ".".join(map(str, max(found)))
    return result


def inspect(root):
    files, requirements, providers = [], {}, {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            if stream.read(4) != b"\x7fELF":
                continue
        text = subprocess.check_output(
            ["readelf", "--version-info", "--wide", str(path)], text=True, env=dict(os.environ, LC_ALL="C")
        )
        required = versions(text)
        files.append(path)
        for kind, version in required.items():
            relative = path.relative_to(root).as_posix()
            previous = requirements.get(kind, "0")
            if tuple(map(int, version.split("."))) > tuple(map(int, previous.split("."))):
                requirements[kind] = version
                providers[kind] = [relative]
            elif previous == version and len(providers[kind]) < 3:
                providers[kind].append(relative)
    return files, requirements, providers


def check(requirements, declared):
    for kind, version in requirements.items():
        if kind not in declared or tuple(map(int, version.split("."))) > tuple(map(int, declared[kind].split("."))):
            raise ValueError(f"Packaged {kind}_{version} exceeds the declared ABI: {declared.get(kind)}")


def private_shlibs(files):
    """Teach dpkg-shlibdeps which SONAMEs this package itself supplies."""
    libraries = set()
    for path in files:
        text = subprocess.check_output(
            ["readelf", "--dynamic", "--wide", str(path)], text=True, env=dict(os.environ, LC_ALL="C")
        )
        for soname in re.findall(r"\(SONAME\).*?\[([^]]+)\]", text):
            match = re.fullmatch(r"(.+)\.so\.(\d[\d.]*)", soname)
            if match:
                libraries.add(f"{match[1]} {match[2]} retrolarium-studio\n")
    return "".join(sorted(libraries))
