"""Positive export parity checks using small generated PE images."""

import contextlib
import io
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

WINDOWS = Path(__file__).resolve().parents[1] / "tools/windows"
with patch.object(sys, "path", [str(WINDOWS), *sys.path]), patch.dict(sys.modules):
    from check_yy_abi import compare, main, read_exports

SECTION_RVA = 0x1000
SECTION_RAW = 0x400


def make_dll(machine, bits, names, slots=None, base=1):
    """Build a non-runnable DLL image containing only an export section."""
    names = sorted(names)
    slots = list(range(len(names))) if slots is None else slots
    function_count = max(slots) + 1
    functions_rva = SECTION_RVA + 40
    names_rva = functions_rva + 4 * function_count
    ordinals_rva = names_rva + 4 * len(names)
    strings_rva = ordinals_rva + 2 * len(names)

    strings = bytearray(b"retrolarium_yy.dll\0")
    name_rvas = []
    for name in names:
        name_rvas.append(strings_rva + len(strings))
        strings += name.encode("ascii") + b"\0"
    code_rva = strings_rva + len(strings)
    functions = [0] * function_count
    for slot in slots:
        functions[slot] = code_rva + slot

    section = struct.pack(
        "<IIHHIIIIIII",
        0,
        0,
        0,
        0,
        strings_rva,
        base,
        function_count,
        len(names),
        functions_rva,
        names_rva,
        ordinals_rva,
    )
    section += struct.pack(f"<{function_count}I", *functions)
    section += struct.pack(f"<{len(names)}I", *name_rvas)
    section += struct.pack(f"<{len(names)}H", *slots)
    section += strings + b"\xc3" * function_count

    directories = 96 if bits == 32 else 112
    optional = bytearray(directories + 16 * 8)
    struct.pack_into("<H", optional, 0, 0x10B if bits == 32 else 0x20B)
    struct.pack_into("<I", optional, directories - 4, 16)
    struct.pack_into("<II", optional, directories, SECTION_RVA, code_rva - SECTION_RVA)
    headers = b"MZ".ljust(60, b"\0") + struct.pack("<I", 64)
    headers += b"PE\0\0" + struct.pack("<HHIIIHH", machine, 1, 0, 0, 0, len(optional), 0x2002)
    headers += optional
    headers += struct.pack("<8sIIII16x", b".edata", len(section), SECTION_RVA, len(section), SECTION_RAW)
    return headers.ljust(SECTION_RAW, b"\0") + section


class CheckYyAbiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def run_main(self, reference, candidate):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main([str(reference), str(candidate)])
        return status, output.getvalue()

    def test_x86_decorated_names_match(self):
        names = [f"Example{index:03}@{index % 8 * 4}" for index in range(677)]
        image = make_dll(0x14C, 32, names)
        reference = self.write("reference.dll", image)
        candidate = self.write("candidate.dll", image)
        exports = read_exports(reference)
        self.assertEqual(exports.arch, "x86")
        self.assertEqual(exports.names, {name: index for index, name in enumerate(names, 1)})
        status, output = self.run_main(reference, candidate)
        self.assertEqual(status, 0)
        self.assertIn("Ordinal drift (informational): 0\n", output)
        self.assertIn("PASS", output)

    def test_x64_ordinal_drift_is_reported_and_accepted(self):
        names = [f"Example{index:03}" for index in range(227)]
        reference = self.write("reference.dll", make_dll(0x8664, 64, names))
        slots = [1, 0, *range(2, 227)]
        candidate = self.write("candidate.dll", make_dll(0x8664, 64, names, slots))
        problems, drift = compare(read_exports(reference), read_exports(candidate))
        self.assertEqual(problems, [])
        self.assertEqual(drift, [("Example000", 1, 2), ("Example001", 2, 1)])
        status, output = self.run_main(reference, candidate)
        self.assertEqual(status, 0)
        self.assertIn("  Example000: 1 -> 2\n", output)
        self.assertIn("PASS", output)

    def test_unused_ordinals_are_not_exports(self):
        path = self.write("sparse.dll", make_dll(0x8664, 64, ["First", "Second"], slots=[0, 3], base=5))
        exports = read_exports(path)
        self.assertEqual(exports.names, {"First": 5, "Second": 8})
        self.assertEqual(exports.forwarders, [])
        self.assertEqual(exports.ordinal_only, [])


if __name__ == "__main__":
    unittest.main()
