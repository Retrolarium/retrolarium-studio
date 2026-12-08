"""Keep original game values and encoded ROM fragments out of public recipes."""

from __future__ import annotations

import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
ENCODED_BYTES = re.compile(r"(?:[0-9a-fA-F]{2}\s+){8,}[0-9a-fA-F]{2}")


def problems(document, path=""):
    found = []
    if isinstance(document, dict):
        for key, value in document.items():
            address = f"{path}.{key}" if path else key
            if key in {"old", "before", "balance_old"}:
                found.append(f"{address}: original values belong only in private runtime evidence")
            if key.startswith("expected_") and "byte" in key:
                found.append(f"{address}: encoded byte preconditions belong only in private runtime evidence")
            if (
                key == "rom_affected_range"
                and isinstance(value, dict)
                and any(name in value for name in ("before_sha256", "after_sha256"))
            ):
                found.append(f"{address}: pin the full input/output image instead of a short byte range")
            found.extend(problems(value, address))
    elif isinstance(document, list):
        for index, value in enumerate(document):
            found.extend(problems(value, f"{path}[{index}]"))
    elif isinstance(document, str) and ENCODED_BYTES.search(document):
        found.append(f"{path}: encoded byte sequences belong only in private runtime evidence")
    return found


def main():
    found = []
    for path in sorted((ROOT / "tools/gui_regression").rglob("*.json")):
        found.extend(
            f"{path.relative_to(ROOT)}: {message}" for message in problems(json.loads(path.read_text(encoding="utf-8")))
        )
    for message in found:
        print(message)
    print(f"{len(found)} original-value or ROM-fragment declarations in public GUI recipes")
    return bool(found)


if __name__ == "__main__":
    raise SystemExit(main())
