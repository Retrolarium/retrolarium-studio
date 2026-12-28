"""Compare the exports of two retrolarium_yy.dll builds without executing them.

REFERENCE is the production DLL; CANDIDATE is an experimental build for the same
architecture. Export names, including stdcall decoration, must match exactly.
Ordinal differences are reported but accepted: clients import by name.
"""

import argparse
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

from pe import inspect

# (COFF machine, optional header bits): (architecture, production named exports)
PROFILES = {(0x14C, 32): ("x86", 677), (0x8664, 64): ("x64", 227)}
IMAGE_FILE_DLL = 0x2000


@dataclass
class Exports:
    arch: str
    sha256: str
    names: dict[str, int]  # public name -> biased ordinal
    forwarders: list[str]
    ordinal_only: list[int]


def read_exports(path):
    info = inspect(path)
    profile = PROFILES.get((int(info["machine"], 16), info["bits"]))
    if profile is None:
        raise ValueError(f"{path}: unsupported machine/PE format: {info['machine']}, PE{info['bits']}")

    data = Path(path).read_bytes()
    pe = struct.unpack_from("<I", data, 60)[0]
    if data[pe : pe + 4] != b"PE\0\0":
        raise ValueError(f"{path}: missing PE signature")
    section_count = struct.unpack_from("<H", data, pe + 6)[0]
    optional_size, characteristics = struct.unpack_from("<HH", data, pe + 20)
    if not characteristics & IMAGE_FILE_DLL:
        raise ValueError(f"{path}: not a DLL")

    optional = pe + 24
    directories = optional + (96 if info["bits"] == 32 else 112)
    directory_count = struct.unpack_from("<I", data, directories - 4)[0]
    export_rva, export_size = struct.unpack_from("<II", data, directories) if directory_count else (0, 0)
    if not export_rva or not export_size:
        raise ValueError(f"{path}: no export directory")
    sections = [
        struct.unpack_from("<III", data, optional + optional_size + 40 * index + 12) for index in range(section_count)
    ]

    def offset(rva, size):
        # Unlike the import reader, never treat an unmapped RVA as a file offset.
        for start, length, raw in sections:
            if start <= rva and rva + size <= start + length and raw + rva - start + size <= len(data):
                return raw + rva - start
        raise ValueError(f"{path}: export data at RVA {rva:#x} is not backed by the file")

    def table(rva, count, code):
        if not count:
            return ()
        layout = f"<{count}{code}"
        return struct.unpack_from(layout, data, offset(rva, struct.calcsize(layout)))

    def string(rva):
        start = offset(rva, 1)
        return data[start : data.index(b"\0", start)].decode("ascii")

    base, function_count, name_count, functions_rva, names_rva, ordinals_rva = struct.unpack_from(
        "<6I", data, offset(export_rva, 40) + 16
    )
    functions = table(functions_rva, function_count, "I")
    slots = table(ordinals_rva, name_count, "H")
    names = {}
    for name_rva, slot in zip(table(names_rva, name_count, "I"), slots):
        name = string(name_rva)
        if not name or name in names:
            raise ValueError(f"{path}: empty or duplicate export name: {name!r}")
        if slot >= function_count or not functions[slot]:
            raise ValueError(f"{path}: export has no address: {name}")
        names[name] = base + slot

    # An address inside the export directory is a forwarder string. A zero
    # address is an unused ordinal, not an export.
    named = set(slots)
    return Exports(
        arch=profile[0],
        sha256=info["sha256"],
        names=names,
        forwarders=sorted(
            name for name, ordinal in names.items() if 0 <= functions[ordinal - base] - export_rva < export_size
        ),
        ordinal_only=[base + slot for slot, address in enumerate(functions) if address and slot not in named],
    )


def compare(reference, candidate):
    """Return ABI problems and the accepted (name, old, new) ordinal drift."""
    problems = []
    if reference.arch != candidate.arch:
        problems.append(f"architecture differs: reference {reference.arch}, candidate {candidate.arch}")
    expected = dict(PROFILES.values())[reference.arch]
    if len(reference.names) != expected:
        problems.append(
            f"reference has {len(reference.names)} named exports; production {reference.arch} has {expected}"
        )
    for label, exports in (("reference", reference), ("candidate", candidate)):
        problems += [f"{label} forwarder: {name}" for name in exports.forwarders]
        problems += [f"{label} ordinal-only export: #{ordinal}" for ordinal in exports.ordinal_only]
    problems += [f"missing export: {name}" for name in sorted(reference.names.keys() - candidate.names.keys())]
    problems += [f"extra export: {name}" for name in sorted(candidate.names.keys() - reference.names.keys())]
    drift = [
        (name, reference.names[name], candidate.names[name])
        for name in sorted(reference.names.keys() & candidate.names.keys())
        if reference.names[name] != candidate.names[name]
    ]
    return problems, drift


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reference", type=Path, metavar="REFERENCE")
    parser.add_argument("candidate", type=Path, metavar="CANDIDATE")
    args = parser.parse_args(argv)
    try:
        reference = read_exports(args.reference)
        candidate = read_exports(args.candidate)
    except (OSError, ValueError, struct.error) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1

    for label, exports in (("reference", reference), ("candidate", candidate)):
        print(f"{label}: {exports.arch}, {len(exports.names)} named exports, sha256 {exports.sha256}")
    problems, drift = compare(reference, candidate)
    print(f"Ordinal drift (informational): {len(drift)}")
    for name, old, new in drift:
        print(f"  {name}: {old} -> {new}")
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1
    print("PASS: exported names match")
    return 0


if __name__ == "__main__":
    sys.exit(main())
