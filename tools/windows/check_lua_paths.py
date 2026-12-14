"""Local Windows acceptance check. Supply an installed MAME and a private NES cartridge."""

import argparse
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mame", type=Path)
    parser.add_argument("cartridge", type=Path)
    args = parser.parse_args()
    mame = args.mame.resolve(strict=True)
    cartridge = args.cartridge.resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        folder = root / "Мой тест"
        folder.mkdir()
        script = folder / "control.lua"
        script.write_text(
            r"""
local name = [==[Мой тест/команда]==]
local file = assert(io.open(name .. ".tmp", "wb"))
assert(file:write("ready"))
assert(file:close())
assert(os.rename(name .. ".tmp", name))
local input = assert(io.open(name, "rb"))
assert(input:read("*a") == "ready")
assert(input:close())
assert(os.remove(name))
print("STUDIO_LUA_PATH_OK")
""",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                str(mame),
                "nes",
                "-cart",
                str(cartridge),
                "-window",
                "-video",
                "gdi",
                "-sound",
                "none",
                "-skip_gameinfo",
                "-nothrottle",
                "-seconds_to_run",
                "4",
                "-autoboot_delay",
                "0",
                "-autoboot_script",
                str(script),
            ],
            cwd=root,
            stdout=subprocess.PIPE,
            timeout=90,
            check=True,
        )
        if b"STUDIO_LUA_PATH_OK" not in result.stdout or set(folder.iterdir()) != {script}:
            raise SystemExit("MAME did not complete the Lua control file round trip")
        print("PASS: Lua script and control files in a Unicode directory")


if __name__ == "__main__":
    main()
