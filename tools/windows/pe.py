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
    rva = struct.unpack_from("<I", data, directories + 8)[0]
    if rva:
        at = offset(rva)
        stride = bits // 8
        fmt = "<I" if bits == 32 else "<Q"
        while any(data[at : at + 20]):
            original, _, _, name, first = struct.unpack_from("<IIIII", data, at)
            dll = string(offset(name)).lower()
            thunk = offset(original or first)
            names = []
            while value := struct.unpack_from(fmt, data, thunk)[0]:
                names.append("#" + str(value & 65535) if value & (1 << (bits - 1)) else string(offset(value) + 2))
                thunk += stride
            imports[dll] = names
            at += 20
    return {
        "path": path.name,
        "machine": hex(machine),
        "bits": bits,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "subsystem_version": list(struct.unpack_from("<HH", data, opt + 48)),
        "imports": imports,
    }
