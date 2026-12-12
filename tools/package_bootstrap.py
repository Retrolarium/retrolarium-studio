"""Write the flat packaged Kit entry point, including isolated Python launchers."""

from pathlib import Path

ENTRY_POINT = """from pathlib import Path
import sys

# -I omits the script directory; the package root is an explicit trusted input.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from retrolarium_kit.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
"""


def write_kit_entrypoint(directory: Path) -> None:
    (directory / "rltool.py").write_text(ENTRY_POINT, encoding="utf-8", newline="\n")
