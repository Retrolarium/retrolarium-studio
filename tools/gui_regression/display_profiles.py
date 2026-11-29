"""Explicit display contracts for local, real-widget GUI runs."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re


def validate_profile(value: dict) -> dict:
    if (
        not isinstance(value, dict)
        or value.get("schema") != "retrolarium.gui-display-profile"
        or value.get("schema_version") != 1
    ):
        raise ValueError("Unsupported GUI display profile")
    if not isinstance(value.get("id"), str) or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", value["id"]):
        raise ValueError("Display profile needs a filesystem-safe id")
    size = value.get("framebuffer")
    if not isinstance(size, list) or len(size) != 2 or any(type(v) is not int or not 640 <= v <= 16384 for v in size):
        raise ValueError("Display framebuffer must contain two pixel dimensions from 640 to 16384")
    scale = value.get("scale")
    if type(scale) not in (int, float) or not math.isfinite(scale) or not 0.5 <= scale <= 4:
        raise ValueError("Display scale must be finite and between 0.5 and 4")
    if value.get("platform") not in ("xcb", "cocoa", "windows"):
        raise ValueError("Display profile needs the actual expected Qt platform")
    return {
        "schema": value["schema"],
        "schema_version": 1,
        "id": value["id"],
        "framebuffer": size,
        "scale": float(scale),
        "platform": value["platform"],
    }


def load_profile(path: Path) -> dict:
    return validate_profile(json.loads(path.read_text(encoding="utf-8")))


def profile_environment(environment: dict, profile: dict) -> dict:
    """Control this one child, never the owner's session or monitor settings."""
    result = dict(environment)
    for key in (
        "QT_SCALE_FACTOR",
        "QT_SCREEN_SCALE_FACTORS",
        "QT_AUTO_SCREEN_SCALE_FACTOR",
        "QT_FONT_DPI",
        "QT_DEVICE_PIXEL_RATIO",
        "QT_ENABLE_HIGHDPI_SCALING",
    ):
        result.pop(key, None)
    result["QT_SCALE_FACTOR"] = str(profile["scale"])
    result["QT_QPA_PLATFORM"] = profile["platform"]
    return result


def verify_result(report: dict, profile: dict) -> None:
    evidence = report.get("display_acceptance", {})
    if evidence.get("profile") != profile or evidence.get("verified") is not True:
        raise ValueError("Native driver did not verify the requested display profile")
    checks = evidence.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("Display acceptance has no observed stages")
    stages = {c.get("stage") for c in checks}
    if not {"initial-window", "project-ready"} <= stages or not any(
        "reopened" in stage for stage in stages if isinstance(stage, str)
    ):
        raise ValueError("Display acceptance lacks initial, loaded or reopened geometry")
    for check in checks:
        if check.get("platform") != profile["platform"] or check.get("fits_work_area") is not True:
            raise ValueError("A display stage used another platform or an inaccessible window")
        ratio = check.get("device_pixel_ratio")
        if type(ratio) not in (int, float) or not math.isfinite(ratio) or abs(ratio - profile["scale"]) > 0.02:
            raise ValueError("Observed device pixel ratio differs from the display contract")
        pixels = check.get("framebuffer")
        if (
            not isinstance(pixels, list)
            or len(pixels) != 2
            or any(abs(a - b) > math.ceil(ratio) for a, b in zip(pixels, profile["framebuffer"]))
        ):
            raise ValueError("Observed framebuffer differs from the display contract")
        if check.get("required_controls_accessible") is not True:
            raise ValueError("Required controls were outside the visible client area")
        if check.get("kind_rail_controls_fit") is not True:
            raise ValueError("Kind controls are clipped or the selected kind is inaccessible")
        typography = check.get("typography", {})
        expected = typography.get("body_css_pixels")
        actual = typography.get("body_resolved_pixels")
        if (
            type(expected) not in (int, float)
            or not math.isfinite(expected)
            or abs(expected - 13.0) > 0.01
            or type(actual) not in (int, float)
            or not math.isfinite(actual)
            or abs(actual - expected) > 1.0
        ):
            raise ValueError("Observed body font is missing or differs from its logical CSS pixel size")


def default_profiles(platform: str = "xcb") -> list[dict]:
    modes = [
        ("sxga", [1280, 1024], (1, 1.25)),
        ("fhd", [1920, 1080], (1, 1.25, 1.5, 1.75)),
        ("qhd", [2560, 1440], (1, 1.5, 2)),
        ("uhd4k", [3840, 2160], (1, 1.5, 2, 2.5)),
        ("uhd8k", [7680, 4320], (1, 2, 4)),
    ]
    return [
        validate_profile(
            dict(
                schema="retrolarium.gui-display-profile",
                schema_version=1,
                id=f"{name}-{round(scale * 100)}",
                framebuffer=size,
                scale=scale,
                platform=platform,
            )
        )
        for name, size, scales in modes
        for scale in scales
    ]
