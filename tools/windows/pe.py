"""Read package architecture, OS floor and imports without executing PE files."""

import hashlib
import struct
from pathlib import Path


def inspect(path):
    path = Path(path)
    data = path.read_bytes()
    if data[:2] != b"MZ":
        raise ValueError(f"Not a PE file: {path}")
    pe = struct.unpack_from("<I", data, 60)[0]
    machine, count, _, _, _, size, _ = struct.unpack_from("<HHIIIHH", data, pe + 4)
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    if magic not in (0x10B, 0x20B):
        raise ValueError(f"Unknown optional header: {path}")
    bits = 32 if magic == 0x10B else 64
    sections = []
    for n in range(count):
        vs, rva, rs, raw = struct.unpack_from("<IIII", data, opt + size + 40 * n + 8)
        sections.append((rva, max(vs, rs), raw))

    def offset(rva):
        return next((raw + rva - start for start, length, raw in sections if start <= rva < start + length), rva)

    def string(at):
        return data[at : data.index(b"\0", at)].decode("ascii")

    directories = opt + (96 if bits == 32 else 112)
    imports = {}
    directory_count = struct.unpack_from("<I", data, directories - 4)[0]
    fmt = "<I" if bits == 32 else "<Q"
    image_base = struct.unpack_from(fmt, data, opt + (28 if bits == 32 else 24))[0]

    def read_thunks(name, table, base=0):
        if not name or not table:
            raise ValueError(f"Incomplete import descriptor: {path}")
        dll = string(offset(name - base)).lower()
        thunk = offset(table - base)
        names = imports.setdefault(dll, [])
        while value := struct.unpack_from(fmt, data, thunk)[0]:
            names.append("#" + str(value & 65535) if value & (1 << (bits - 1)) else string(offset(value - base) + 2))
            thunk += bits // 8

    for index, width in ((1, 20), (13, 32)):
        if index >= directory_count:
            continue
        rva = struct.unpack_from("<I", data, directories + index * 8)[0]
        if not rva:
            continue
        at = offset(rva)
        while any(data[at : at + width]):
            if index == 1:
                original, _, _, name, first = struct.unpack_from("<5I", data, at)
                read_thunks(name, original or first)
            else:
                # The delay IAT holds helper addresses. Names live in the INT.
                # Old PE32 delay descriptors use VAs instead of RVAs.
                attrs, name, _, _, table, _, _, _ = struct.unpack_from("<8I", data, at)
                read_thunks(name, table, 0 if attrs & 1 else image_base)
            at += width
    imports = {dll: list(dict.fromkeys(names)) for dll, names in imports.items()}
    return {
        "path": path.name,
        "machine": hex(machine),
        "bits": bits,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "subsystem_version": list(struct.unpack_from("<HH", data, opt + 48)),
        "imports": imports,
    }
