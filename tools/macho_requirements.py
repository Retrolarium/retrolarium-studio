"""Deployment requirements of thin and universal macOS binaries."""

import struct

# magic -> byte order, header size (or fat_arch entry size)
THIN = {
    bytes.fromhex(m): (order, size)
    for m, order, size in (("cffaedfe", "<", 32), ("feedfacf", ">", 32), ("cefaedfe", "<", 28), ("feedface", ">", 28))
}
FAT = {
    bytes.fromhex(m): (order, size)
    for m, order, size in (("cafebabe", ">", 20), ("bebafeca", "<", 20), ("cafebabf", ">", 32), ("bfbafeca", "<", 32))
}


def _minimum(data):
    header = THIN.get(bytes(data[:4]))
    if not header or len(data) < header[1]:
        raise ValueError("Invalid Mach-O slice")
    order, offset = header
    count, size = struct.unpack_from(order + "II", data, 16)
    end = offset + size
    if end > len(data):
        raise ValueError("Truncated load commands")
    minimum = 0
    for _ in range(count):
        if offset + 8 > end:
            raise ValueError("Missing load command")
        command, length = struct.unpack_from(order + "II", data, offset)
        if length < 8 or offset + length > end:
            raise ValueError("Invalid load command size")
        if command == 0x32:  # LC_BUILD_VERSION
            if length < 24 or struct.unpack_from(order + "I", data, offset + 8)[0] != 1:
                raise ValueError("Expected macOS LC_BUILD_VERSION")
            minimum = max(minimum, struct.unpack_from(order + "I", data, offset + 12)[0])
        elif command == 0x24:  # LC_VERSION_MIN_MACOSX
            if length < 16:
                raise ValueError("Invalid LC_VERSION_MIN_MACOSX")
            minimum = max(minimum, struct.unpack_from(order + "I", data, offset + 8)[0])
        offset += length
    if offset != end or not minimum:
        raise ValueError("Missing or invalid macOS deployment requirement")
    return minimum


def _slices(data):
    magic = bytes(data[:4])
    if magic in THIN:
        yield _minimum(data)
    elif magic in FAT:
        order, stride = FAT[magic]
        if len(data) < 8:
            raise ValueError("Missing universal header")
        count = struct.unpack_from(order + "I", data, 4)[0]
        table_end = 8 + count * stride
        if not count or table_end > len(data):
            raise ValueError("Invalid universal slice table")
        for entry in range(8, table_end, stride):
            offset, length = struct.unpack_from(order + ("II" if stride == 20 else "QQ"), data, entry + 8)
            if offset < table_end or offset + length > len(data):
                raise ValueError("Invalid universal slice range")
            yield _minimum(data[offset : offset + length])


class Deployment:
    def __init__(self, target):
        major, minor = map(int, target.split("."))
        self.limit = major << 16 | minor << 8
        self.maximum = self.count = 0
        self.path = ""

    def add(self, name, data):
        try:
            for index, value in enumerate(_slices(memoryview(data))):
                self.count += 1
                if value > self.limit:
                    raise ValueError(f"slice {index} needs macOS {_version(value)}, above {_version(self.limit)}")
                if value > self.maximum or (value == self.maximum and name < self.path):
                    self.maximum, self.path = value, name
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc

    def result(self):
        if not self.count:
            raise ValueError("No Mach-O slices in package")
        return {"minos": _version(self.maximum), "path": self.path, "slices": self.count}


def _version(number):
    major, minor, patch = number >> 16, (number >> 8) & 255, number & 255
    return f"{major}.{minor}" + (f".{patch}" if patch else "")


def inspect(root, target):
    deployment = Deployment(target)
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            magic = stream.read(4)
            if magic in THIN or magic in FAT:
                deployment.add(path.relative_to(root).as_posix(), magic + stream.read())
    return deployment.result()
