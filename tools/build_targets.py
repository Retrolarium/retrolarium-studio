"""Canonical package targets; Kit host identifiers remain a separate contract."""

import json
from pathlib import Path

TARGETS = json.loads((Path(__file__).with_name("build") / "targets.json").read_text(encoding="utf-8"))


def windows_target(arch):
    return next(name for name, profile in TARGETS.items() if profile.get("worker_arch") == arch)
