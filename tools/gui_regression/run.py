"""Run one private, real-widget GUI regression in an isolated Studio home.

    python tools/gui_regression/run.py --roms <folder> \
        --scenario tools/gui_regression/smb1_ju_block.json \
        --out build/gui-regression --studio build/win-amd64

The ROM is selected only by its complete SHA-256. Nothing is downloaded by this
runner and no disks are searched beyond --roms. Studio itself prepares the
pinned game repository through the real GUI. Every invocation gets a new run
folder; the runner never removes earlier runs or touches another Studio.

Exit codes: 0 PASS, 1 FAIL, 2 MISSING_INPUT, 3 BASELINE_PENDING, 4 INSPECTED.
Inspection captures read-only GUI metadata, never a regression PASS.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import html
import json
import os
import platform
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import tempfile
import unicodedata
import uuid
import importlib.util

_display_spec = importlib.util.spec_from_file_location(
    "retrolarium_gui_display_profiles", Path(__file__).with_name("display_profiles.py")
)
display_profiles = importlib.util.module_from_spec(_display_spec)
_display_spec.loader.exec_module(display_profiles)

_recipe_spec = importlib.util.spec_from_file_location("retrolarium_gui_recipe", Path(__file__).with_name("recipe.py"))
recipe = importlib.util.module_from_spec(_recipe_spec)
_recipe_spec.loader.exec_module(recipe)

STUDIO_ROOT = Path(__file__).resolve().parents[2]
KIT_ROOT = STUDIO_ROOT.parent / "retrolarium-kit"
CORE_ROOT = STUDIO_ROOT.parent / "retrolarium-core"
STATUS_EXIT = {"PASS": 0, "FAIL": 1, "MISSING_INPUT": 2, "BASELINE_PENDING": 3, "INSPECTED": 4}
SHA256 = re.compile(r"[0-9a-f]{64}")


class InputError(RuntimeError):
    """The one exact private input ROM is absent or ambiguous."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_scenario(path: Path) -> dict:
    return validate_scenario(json.loads(path.read_text(encoding="utf-8")))


def validate_scenario(scenario: dict) -> dict:
    if not isinstance(scenario, dict):
        raise ValueError("the scenario must be a JSON object")
    if scenario.get("schema") != "retrolarium.gui-regression" or scenario.get("schema_version") != 1:
        raise ValueError("unsupported GUI regression scenario schema")
    identifier = scenario.get("id")
    if not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", identifier):
        raise ValueError("the scenario needs a filesystem-safe id")
    digest = scenario.get("input_sha256")
    if not isinstance(digest, str) or not SHA256.fullmatch(digest):
        raise ValueError("input_sha256 must be exactly 64 lowercase hexadecimal digits")
    expected = scenario.get("expected_sha256")
    if expected is not None and (not isinstance(expected, str) or not SHA256.fullmatch(expected)):
        raise ValueError("expected_sha256 must be null or exactly 64 lowercase hexadecimal digits")
    size = scenario.get("artifact_size")
    if size is not None and (type(size) is not int or size <= 0):
        raise ValueError("artifact_size must be a positive integer when declared")
    mirrors = scenario.get("mirrored_documents", [])
    if not isinstance(mirrors, list) or not all(isinstance(item, str) for item in mirrors):
        raise ValueError("mirrored_documents must be a list of fixed document IDs")
    if len(set(mirrors)) != len(mirrors) or not set(mirrors) <= set(scenario.get("switch_documents", [])):
        raise ValueError("every shared document must be visited by the declared navigation")
    for key in ("revision_name", "source", "project", "edit", "artifact", "timeouts"):
        if key not in scenario:
            raise ValueError(f"the scenario has no {key}")
    edit = scenario["edit"]
    if not isinstance(edit, dict):
        raise ValueError("edit must be an object with a fixed GUI operation")
    if "new_transform" in edit:
        recipe.validate_transform(edit["new_transform"])
        if "new" in edit:
            raise ValueError("A recipe uses either an explicit replacement or a transformation")
    library_item = edit.get("library_item")
    if library_item is not None and (not isinstance(library_item, str) or not library_item):
        raise ValueError("library_item must be a nonempty fixed card ID")
    positions = edit.get("object_positions", [])
    if not isinstance(positions, list):
        raise ValueError("object_positions must list explicit map-object translations")
    moved = set()
    for position in positions:
        if not isinstance(position, dict) or not isinstance(position.get("id"), str) or not position["id"]:
            raise ValueError("each object translation needs a fixed ID")
        if position["id"] in moved:
            raise ValueError("object translation IDs must be unique")
        moved.add(position["id"])
        if any(type(position.get(key)) is not int for key in ("dx", "dy")):
            raise ValueError("object translations need integer cell deltas")
        if position["dx"] == position["dy"] == 0:
            raise ValueError("an object translation must change its position")
    changes = edit.get("state_changes", [])
    if not isinstance(changes, list):
        raise ValueError("state_changes must list fixed coupled snapshot changes")
    addresses = set()
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("each state change must be an object")
        address = change.get("path")
        if not isinstance(address, list) or not address or not all(isinstance(part, str) and part for part in address):
            raise ValueError("a coupled state change needs a nonempty string path")
        address = tuple(address)
        if address in addresses:
            raise ValueError("coupled state change paths must be unique")
        addresses.add(address)
        if "new_transform" in change:
            recipe.validate_transform(change["new_transform"])
            if "new" in change:
                raise ValueError("A coupled change uses either a replacement or a transformation")
        if ("new" not in change and "new_transform" not in change) or (
            "old" in change and "new" in change and change["old"] == change["new"]
        ):
            raise ValueError("coupled state changes must declare a distinct replacement or transformation")
    if edit.get("operation") == "tile-fill":
        if any(type(edit.get(key)) is not int for key in ("tile", "x", "y", "new", "region_count")):
            raise ValueError("tile fill requires fixed integer coordinates, pens and region size")
        if edit["tile"] < 0 or not (0 <= edit["x"] < 8 and 0 <= edit["y"] < 8) or not (1 < edit["region_count"] <= 64):
            raise ValueError("tile fill must target a multi-pixel region in a fixed 8x8 tile")
        if not 0 <= edit["new"] < 16 or (
            "old" in edit and (type(edit["old"]) is not int or not 0 <= edit["old"] < 16 or edit["old"] == edit["new"])
        ):
            raise ValueError("tile fill requires distinct valid pens")
        region_hash = edit.get("region_sha256")
        if not isinstance(region_hash, str) or not SHA256.fullmatch(region_hash) or edit.get("state_changes"):
            raise ValueError("tile fill needs a fixed region hash and no unrelated coupled changes")
    validate_workflow_scenario(scenario)
    return scenario


def validate_workflow_scenario(scenario: dict) -> None:
    """Validate the requested workflow before a GUI process can be launched."""
    if "workflow" not in scenario:
        return
    workflow = scenario["workflow"]
    if not isinstance(workflow, dict) or workflow.get("kind") not in (
        "roundtrip",
        "source-project-roundtrip",
        "ips",
        "combined",
        "close",
        "source-cancel",
        "build-recovery",
        "editor",
    ):
        raise ValueError("unsupported GUI workflow")
    if workflow["kind"] == "source-project-roundtrip" and (
        not scenario.get("artifact_size") or scenario["expected_sha256"] == scenario["input_sha256"]
    ):
        raise ValueError("Source roundtrip requires a fixed size and a distinct edit")
    allowed = {"kind"}
    if workflow["kind"] in ("roundtrip", "source-cancel"):
        allowed.add("edited_sha256")
    if workflow["kind"] == "combined":
        allowed.add("steps")
    if workflow["kind"] == "close":
        allowed.update(("choice", "edited_sha256"))
    if workflow["kind"] == "editor":
        allowed.add("tool")
    if set(workflow) - allowed:
        raise ValueError("unknown GUI workflow options")
    if workflow["kind"] in ("roundtrip", "source-cancel"):
        edited = workflow.get("edited_sha256")
        if not isinstance(edited, str) or not SHA256.fullmatch(edited) or edited == scenario["input_sha256"]:
            raise ValueError("roundtrip requires a distinct reviewed edited_sha256")
        if scenario["expected_sha256"] != scenario["input_sha256"]:
            raise ValueError("roundtrip must finish with the exact original input hash")

    if workflow["kind"] == "build-recovery":
        expected = scenario.get("expected_sha256")
        if not isinstance(expected, str) or not SHA256.fullmatch(expected) or expected == scenario["input_sha256"]:
            raise ValueError("build recovery requires a distinct reviewed edited outcome")

    if workflow["kind"] == "editor":
        operations = {
            "fill": "tile-fill",
            "delete-object": "delete-map-object",
            "reorder-frames": "reorder-animation-frames",
            "note-length": "sequence-length",
            "copy-paste": "copy-paste-map-object",
        }
        if workflow.get("tool") not in operations or scenario["edit"].get("operation") != operations[workflow["tool"]]:
            raise ValueError("unsupported editor tool or mismatching fixed operation")
        if workflow["tool"] == "copy-paste":
            edit = scenario["edit"]
            preparation = edit.get("delete_before_paste")
            if preparation is not None:
                if not isinstance(preparation, dict):
                    raise ValueError("Paste preparation must be one explicit deletion recipe")
                validate_workflow_scenario(
                    dict(scenario, edit=preparation, workflow=dict(kind="editor", tool="delete-object"))
                )
            fields = {"id", "label", "x", "y", "width", "height", "movable", "outlined"}
            if any(not isinstance(edit.get(key), dict) or set(edit[key]) != fields for key in ("object", "pasted")):
                raise ValueError("Copy/paste needs exact fixed source and pasted object records")
            if (
                not edit["object"]["id"]
                or not edit["pasted"]["id"]
                or edit["object"]["id"] == edit["pasted"]["id"]
                or any(edit["object"][key] != edit["pasted"][key] for key in fields - {"id", "x", "y"})
            ):
                raise ValueError("The pasted object must be one exact copy with a new identity and position")
            payload = edit.get("payload", {})
            if (
                payload.get("schema") != "retrolarium.castle-excellent-object"
                or payload.get("schema_version") != 1
                or type(payload.get("encoded_type")) is not int
                or payload["encoded_type"] < 0
                or any(type(payload.get(key)) is not int or payload[key] < 0 for key in ("x", "y"))
                or not isinstance(edit.get("destination"), dict)
                or set(edit["destination"]) != {"x", "y"}
                or any(type(edit["destination"][key]) is not int or edit["destination"][key] < 0 for key in ("x", "y"))
                or edit.get("state_changes")
            ):
                raise ValueError("Copy/paste requires the exact compatible source payload without unrelated edits")
        if workflow["tool"] == "note-length":
            edit = scenario["edit"]
            if (
                not isinstance(edit.get("channel"), str)
                or not edit["channel"]
                or not isinstance(edit.get("note"), str)
                or not edit["note"]
                or type(edit.get("new")) is not int
                or edit["new"] < 1
                or ("old" in edit and (type(edit["old"]) is not int or edit["old"] < 1 or edit["old"] == edit["new"]))
            ):
                raise ValueError("Note duration requires an exact channel/note and distinct positive tick lengths")
            if type(edit.get("pitch")) is not int or not 0 <= edit["pitch"] <= 127:
                raise ValueError("Note duration requires its fixed original pitch")
            for change in edit.get("state_changes", []):
                address = change["path"]
                if (
                    len(address) != 5
                    or address[0] != "channels"
                    or address[2] != "notes"
                    or not address[1].isdigit()
                    or not address[3].isdigit()
                    or address[4] not in ("start", "length")
                ):
                    raise ValueError("Note duration coupled changes may only pin exact note timing fields")
        if workflow["tool"] == "reorder-frames":
            edit = scenario["edit"]
            if (
                any(type(edit.get(key)) is not int for key in ("from", "to", "frame_count"))
                or edit["frame_count"] < 2
                or not (0 <= edit["from"] < edit["frame_count"])
                or not (0 <= edit["to"] < edit["frame_count"])
                or abs(edit["from"] - edit["to"]) != 1
                or edit.get("state_changes")
                or edit.get("frame_identity") not in ("slot", "content")
            ):
                raise ValueError(
                    "Frame reorder requires two fixed adjacent slots, identity behavior and the exact frame count"
                )
        if workflow["tool"] == "delete-object":
            edit = scenario["edit"]
            target = edit.get("object")
            fields = {"id", "label", "x", "y", "width", "height", "movable", "outlined"}
            if not isinstance(target, dict) or set(target) != fields or not target.get("id"):
                raise ValueError("Deletion needs an exact fixed map object, including its original bounds")
            prefix = edit.get("renumber_prefix")
            if prefix is not None and (
                not isinstance(prefix, str)
                or not prefix
                or not target["id"].startswith(prefix)
                or not target["id"][len(prefix) :].isdigit()
            ):
                raise ValueError("Deletion renumbering must target an explicit numeric object namespace")
            for change in edit.get("state_changes", []):
                if (
                    len(change["path"]) != 3
                    or change["path"][0] != "cells"
                    or not all(part.isdigit() for part in change["path"][1:])
                ):
                    raise ValueError("Deletion coupled changes may only pin exact map cells")

    if workflow["kind"] == "close":
        choice = workflow.get("choice")
        edited = workflow.get("edited_sha256")
        if choice not in ("save", "discard", "cancel"):
            raise ValueError("close needs one fixed Save/Discard/Cancel choice")
        if not isinstance(edited, str) or not SHA256.fullmatch(edited) or edited == scenario["input_sha256"]:
            raise ValueError("close requires a distinct reviewed edited_sha256")
        expected = scenario["input_sha256"] if choice == "discard" else edited
        if scenario["expected_sha256"] != expected:
            raise ValueError("close final hash differs from the fixed choice's expected outcome")

    if workflow["kind"] == "combined":
        steps = workflow.get("steps")
        if not isinstance(steps, list) or len(steps) < 3:
            raise ValueError("combined needs fixed level, graphics and music edits")
        identities = set()
        kinds = set()
        for step in steps:
            if not isinstance(step, dict) or set(step) - {
                "case",
                "project",
                "edit",
                "switch_documents",
                "mirrored_documents",
            }:
                raise ValueError("unknown combined step fields")
            if not all(key in step for key in ("case", "project", "edit", "switch_documents")):
                raise ValueError("combined steps require a fixed case, project, edit and navigation")
            identity = (step["project"].get("kind"), step["project"].get("document"))
            if identity in identities:
                raise ValueError("combined steps must target distinct documents")
            identities.add(identity)
            kinds.add(identity[0])
            if identity[0] not in scenario["expected_kinds"] or identity[0] in ("demo", "playtest"):
                raise ValueError("combined targets an undeclared or excluded tab")
            if any(
                step["project"].get(key) != scenario["project"].get(key)
                for key in ("name", "revision", "platform", "codec")
            ):
                raise ValueError("combined steps must use the same exact game profile")
            nested = {key: value for key, value in scenario.items() if key != "workflow"}
            nested.update({key: value for key, value in step.items() if key != "case"})
            nested["id"] = step["case"]
            validate_scenario(nested)
        if not (kinds & {"levels", "rooms"}) or not (kinds & {"graphics", "tiles"}) or not kinds & {"sound", "music"}:
            raise ValueError("combined must cover level, graphics and music tabs")
        if scenario["project"] != steps[0]["project"] or scenario["edit"] != steps[0]["edit"]:
            raise ValueError("combined primary context must match its first fixed step")


def reference_fill_region(pixels: list, x: int, y: int) -> list[int]:
    """Four-connected reference region, computed from the pre-edit state only."""
    if len(pixels) != 64 or not (0 <= x < 8 and 0 <= y < 8):
        raise ValueError("fill region requires an 8x8 tile and valid fixed point")
    start = y * 8 + x
    color = pixels[start]
    pending = [start]
    region = set()
    while pending:
        at = pending.pop()
        if at in region or pixels[at] != color:
            continue
        region.add(at)
        px, py = at % 8, at // 8
        pending.extend(
            ny * 8 + nx
            for nx, ny in ((px - 1, py), (px + 1, py), (px, py - 1), (px, py + 1))
            if 0 <= nx < 8 and 0 <= ny < 8
        )
    return sorted(region)


def apply_ips(original: bytes, patch: bytes) -> bytes:
    """Apply ordinary IPS data/RLE records independently of Kit's patch writer."""
    if not patch.startswith(b"PATCH"):
        raise ValueError("IPS header is missing")
    result = bytearray(original)
    cursor = 5

    def take(count: int) -> bytes:
        nonlocal cursor
        if cursor + count > len(patch):
            raise ValueError("IPS record or terminator is incomplete")
        value = patch[cursor : cursor + count]
        cursor += count
        return value

    while True:
        address = take(3)
        if address == b"EOF":
            break
        offset = int.from_bytes(address, "big")
        size = int.from_bytes(take(2), "big")
        if size:
            data = take(size)
        else:
            size = int.from_bytes(take(2), "big")
            data = take(1) * size
        end = offset + size
        if end > len(result):
            result.extend(b"\0" * (end - len(result)))
        result[offset:end] = data
    remaining = len(patch) - cursor
    if remaining == 3:
        final_size = int.from_bytes(take(3), "big")
        del result[final_size:]
        if final_size > len(result):
            result.extend(b"\0" * (final_size - len(result)))
    elif remaining:
        raise ValueError("IPS has unexpected bytes after its terminator")
    return bytes(result)


def reference_paste_state(before: dict, edit: dict) -> dict:
    if [item for item in before["objects"] if item["id"] == edit["object"]["id"]] != [edit["object"]]:
        raise ValueError("The fixed clipboard source object differs from its original record")
    if any(item["id"] == edit["pasted"]["id"] for item in before["objects"]):
        raise ValueError("The pasted object's new identity already exists")
    expected = copy.deepcopy(before)
    expected["objects"] = sorted(expected["objects"] + [copy.deepcopy(edit["pasted"])], key=lambda item: item["id"])
    return expected


def reference_note_duration_state(before: dict, edit: dict) -> dict:
    edit = recipe.resolve(edit, before)
    expected = copy.deepcopy(before)
    targets = [
        note
        for channel in expected["channels"]
        if channel["id"] == edit["channel"]
        for note in channel["notes"]
        if note["id"] == edit["note"]
    ]
    if (
        len(targets) != 1
        or targets[0].get("length_editable") is not True
        or targets[0]["length"] != edit["old"]
        or targets[0].get("pitch") != edit["pitch"]
    ):
        raise ValueError("The fixed note duration is missing, read-only or differs from its original length/pitch")
    targets[0]["length"] = edit["new"]
    for change in edit.get("state_changes", []):
        _, channel, _, note, field = change["path"]
        target = expected["channels"][int(channel)]["notes"][int(note)]
        if target is targets[0] and field == "length":
            raise ValueError("A coupled timing change cannot replace the primary fixed note duration")
        if target[field] != change["old"]:
            raise ValueError("The coupled note timing differs from its fixed original value")
        target[field] = change["new"]
    return expected


def reference_reorder_state(before: dict, edit: dict) -> dict:
    frames = before.get("frames")
    if (
        not isinstance(frames, list)
        or len(frames) != edit["frame_count"]
        or any(not isinstance(frame, dict) or frame.get("frame") != index for index, frame in enumerate(frames))
    ):
        raise ValueError("Frame reorder lacks every original frame in its fixed slot")
    for frame in frames:
        if (
            not all(
                isinstance(frame.get(key), str) and frame[key] for key in ("frame_id", "frame_label", "render_sha256")
            )
            or not SHA256.fullmatch(frame["render_sha256"])
            or any(type(frame.get(key)) is not int or frame[key] < 1 for key in ("render_width", "render_height"))
        ):
            raise ValueError("Frame reorder requires every original image and frame identity")
    first, second = edit["from"], edit["to"]
    slot_fields = ("frame_id", "frame_label", "frame_detail") if edit["frame_identity"] == "slot" else ()
    a, b = (
        {key: value for key, value in frames[index].items() if key not in ("frame", *slot_fields)}
        for index in (first, second)
    )
    if a == b:
        raise ValueError("The fixed frames are identical; their reorder cannot prove an edit")
    expected = copy.deepcopy(before)
    for destination, source in ((first, second), (second, first)):
        expected["frames"][destination] = dict(copy.deepcopy(frames[source]), frame=destination)
        for key in slot_fields:
            expected["frames"][destination][key] = frames[destination][key]
    return expected


def reference_delete_state(before: dict, edit: dict) -> dict:
    """Remove one pinned record and explicitly renumber its array-backed namespace."""
    edit = recipe.resolve(edit, before)
    target = edit["object"]
    if [item for item in before["objects"] if item["id"] == target["id"]] != [target]:
        raise ValueError("The deletion target differs from its fixed original object")
    expected = copy.deepcopy(before)
    objects = []
    prefix = edit.get("renumber_prefix")
    for item in expected["objects"]:
        if item["id"] == target["id"]:
            continue
        if prefix and item["id"].startswith(prefix):
            suffix = item["id"][len(prefix) :]
            if suffix.isdigit() and int(suffix) > int(target["id"][len(prefix) :]):
                item["id"] = prefix + str(int(suffix) - 1)
        objects.append(item)
    expected["objects"] = sorted(objects, key=lambda item: item["id"])
    for change in edit.get("state_changes", []):
        _, y, x = change["path"]
        row = expected["cells"][int(y)]
        if row[int(x)] != change["old"]:
            raise ValueError("The deletion's coupled map cell differs from its fixed original value")
        row[int(x)] = change["new"]
    return expected


def relative_to_run(path: Path, root: Path) -> Path:
    """Return a resolved relative path, preserving the on-disk spelling of its suffix."""
    path = path.resolve()
    root = root.resolve()
    try:
        return path.relative_to(root)
    except ValueError:
        # Qt and Python may disagree on Unicode composition on the same volume.
        # Compare whole components and confirm identity on disk. Two directories
        # with canonically equivalent names can be distinct on other volumes.
        depth = len(root.parts)
        prefix = Path(*path.parts[:depth])
        if unicodedata.normalize("NFC", str(prefix)) != unicodedata.normalize("NFC", str(root)):
            raise
        if not root.is_dir() or not prefix.samefile(root):
            raise
        return Path(*path.parts[depth:])


def verify_source_roundtrip(report: dict, recipe: dict, run_dir: Path) -> dict:
    if report.get("status") not in {"BASELINE_PENDING", "PASS"} or not report.get("workflow_result", {}).get(
        "complete"
    ):
        raise ValueError(
            f"Native GUI did not complete: {report.get('stop_reason', report.get('reason', report.get('status')))}"
        )
    builds = report.get("workflow_builds", [])
    stages = ["unmodified", "edited", "after-undo", "after-redo", "after-reopen"]
    if [item["stage"] for item in builds] != stages:
        raise ValueError("Source roundtrip must retain five distinct build stages")
    by_stage = {item["stage"]: item for item in builds}
    if len({Path(item["path"]).resolve() for item in builds}) != 5:
        raise ValueError("Each build needs a separate retained ROM")
    images = {}
    for stage, item in by_stage.items():
        path = Path(item["path"]).resolve()
        relative_to_run(path, run_dir)
        data = path.read_bytes()
        if len(data) != recipe["artifact_size"] or hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError(f"Retained {stage} ROM differs from native evidence")
        images[stage] = data
    if images["unmodified"] != images["after-undo"]:
        raise ValueError("Undo does not restore every original ROM byte")
    if by_stage["unmodified"]["sha256"] != recipe["input_sha256"]:
        raise ValueError("Unchanged source does not rebuild the original ROM")
    if images["edited"] == images["unmodified"] or any(
        images[stage] != images["edited"] for stage in ("after-redo", "after-reopen")
    ):
        raise ValueError("Edit/Redo/reopen ROMs do not preserve one identical change")
    actual = by_stage["edited"]["sha256"]
    if recipe.get("expected_sha256") is not None and actual != recipe["expected_sha256"]:
        raise ValueError("Edited ROM differs from the recipe's expected hash")
    if recipe.get("playtest"):
        play = report.get("native_playtest", {})
        if (
            play.get("stage") != recipe["playtest"]["stage"]
            or len(play.get("ram_map_cells", [])) != 176
            or report.get("mame_top_overscan_clear") is not True
            or any(
                play.get(k) is not True
                for k in ("all_176_cells_match_saved_document", "silent_test_mode", "stopped_from_gui")
            )
        ):
            raise ValueError("Missing or incomplete native stage Playtest evidence")
        frame = Path(play["native_frame_capture"]).resolve()
        relative_to_run(frame, run_dir)
        if not frame.is_file() or not frame.stat().st_size:
            raise ValueError("Missing native Playtest frame")
    offsets = [i for i, (a, b) in enumerate(zip(images["unmodified"], images["edited"])) if a != b]
    expected_offsets = recipe.get("expected_rom_diff_offsets")
    if expected_offsets is not None and offsets != sorted(expected_offsets):
        raise ValueError("GUI edit changed unexpected ROM bytes")
    return {
        "status": "PASS" if recipe.get("expected_sha256") and report["status"] == "PASS" else "BASELINE_PENDING",
        "roundtrip_verified": True,
        "actual_sha256": actual,
        "changed_offsets": offsets,
    }


def verify_workflow_result(report: dict, scenario: dict, rom: Path, run_dir: Path) -> None:
    """Re-read workflow evidence; a native success flag alone is insufficient."""
    workflow = scenario.get("workflow")
    if workflow is None:
        return
    if sha256_file(rom) != scenario["input_sha256"]:
        raise ValueError("The workflow input ROM no longer matches its pinned hash")
    evidence = report.get("workflow_result", {})
    if evidence.get("kind") != workflow["kind"] or evidence.get("complete") is not True:
        raise ValueError("The native GUI did not complete the declared workflow")

    if workflow["kind"] == "source-project-roundtrip":
        checked = verify_source_roundtrip(report, scenario, run_dir)
        if checked["actual_sha256"] != report.get("actual_sha256") or checked["status"] != report["status"]:
            raise ValueError("Native result does not match the retained source roundtrip")
        report.update(checked, workflow_verified=True)
        return

    def local_file(value) -> Path:
        path = Path(value).resolve()
        relative_to_run(path, run_dir)
        if not path.is_file():
            raise ValueError("Workflow evidence file is missing")
        return path

    if workflow["kind"] in ("roundtrip", "source-cancel"):
        expected = {
            "unmodified": scenario["input_sha256"],
            "edited": workflow["edited_sha256"],
            "after-undo": scenario["input_sha256"],
        }
        builds = report.get("workflow_builds", [])
        if not isinstance(builds, list) or [b.get("stage") for b in builds] != list(expected):
            raise ValueError("Roundtrip did not record all three fresh builds in order")
        paths = set()
        for build in builds:
            path = local_file(build.get("path", ""))
            if path in paths:
                raise ValueError("Roundtrip builds must retain independent evidence files")
            paths.add(path)
            if build.get("sha256") != expected[build["stage"]] or sha256_file(path) != expected[build["stage"]]:
                raise ValueError("Roundtrip build does not match its exact pinned hash")
            if build.get("previous_artifact_existed") and build.get("previous_artifact_removed") is not True:
                raise ValueError("Roundtrip reused a prior artifact")
        if not report.get("undo_redo_verified") or evidence.get("original_state_restored") is not True:
            raise ValueError("Roundtrip did not verify the GUI edit and Undo")
        if evidence.get("reopened_original") is not True:
            raise ValueError("Roundtrip did not reopen and verify the original state")
        original_state = evidence.get("original_semantic_sha256")
        if (
            not isinstance(original_state, str)
            or not SHA256.fullmatch(original_state)
            or evidence.get("reopened_semantic_sha256") != original_state
        ):
            raise ValueError("Roundtrip did not preserve the exact reopened semantic snapshot")
        if workflow["kind"] == "source-cancel":
            cancellation = report.get("source_cancellation", {})
            required = (
                "cancel_button_clicked",
                "cancelled_while_busy",
                "process_cancelled",
                "no_project_after_cancel",
                "recovery_requested",
                "recovery_profile_verified",
            )
            if any(cancellation.get(key) is not True for key in required):
                raise ValueError("Source preparation was not actually cancelled and recovered through the GUI")
            process = report.get("source_cancel_process", {})
            if (
                process.get("started") is not True
                or process.get("cancelled") is not True
                or process.get("label") != "Open " + rom.name
            ):
                raise ValueError("The cancelled process is not the exact ROM's active source preparation")
        report["workflow_verified"] = True
    elif workflow["kind"] == "combined":
        states = report.get("workflow_steps")
        if not isinstance(states, list) or len(states) != len(workflow["steps"]):
            raise ValueError("Combined workflow did not verify every fixed step")
        for state, step in zip(states, workflow["steps"]):
            if state.get("step") != step or state.get("undo_redo_verified") is not True:
                raise ValueError("Combined step or Undo/Redo evidence differs from its declaration")
            expected = state.get("expected")
            before = state.get("before")
            if not isinstance(expected, dict) or not isinstance(before, dict) or before == expected:
                raise ValueError("Combined step lacks a distinct exact semantic expectation")
            if any(state.get(key) != expected for key in ("after", "navigated", "reopened")):
                raise ValueError("Combined edits did not all survive navigation and reopening")
        builds = report.get("workflow_builds", [])
        if len(builds) != 1 or builds[0].get("stage") != "combined":
            raise ValueError("Combined workflow requires one fresh final build")
        build = builds[0]
        if (
            build.get("sha256") != report["actual_sha256"]
            or sha256_file(local_file(build.get("path", ""))) != report["actual_sha256"]
        ):
            raise ValueError("Combined retained ROM differs from the final artifact")
        if build.get("previous_artifact_existed") and build.get("previous_artifact_removed") is not True:
            raise ValueError("Combined workflow reused a stale artifact")
        report["workflow_verified"] = True
    elif workflow["kind"] == "close":
        choice = workflow["choice"]
        if evidence.get("choice") != choice or evidence.get("dialog_count") != 1:
            raise ValueError("Unsaved-close did not handle exactly the declared dialog choice")
        before, edited = evidence.get("before"), evidence.get("edited")
        if not isinstance(before, dict) or not isinstance(edited, dict) or before == edited:
            raise ValueError("Unsaved-close lacks distinct exact original and edited states")
        expected = before if choice == "discard" else edited
        if evidence.get("reopened") != expected:
            raise ValueError("Unsaved-close reopening lost data or retained discarded edits")
        if choice == "cancel" and (
            evidence.get("cancel_retained_session") is not True
            or evidence.get("cancel_retained_dirty_edit") is not True
        ):
            raise ValueError("Cancel did not retain the original session and unsaved edit")
        builds = report.get("workflow_builds", [])
        if len(builds) != 1 or builds[0].get("stage") != "close-" + choice:
            raise ValueError("Unsaved-close lacks its fresh final build")
        build = builds[0]
        if (
            build.get("sha256") != scenario["expected_sha256"]
            or sha256_file(local_file(build.get("path", ""))) != scenario["expected_sha256"]
        ):
            raise ValueError("Unsaved-close retained build differs from its pinned outcome")
        if build.get("previous_artifact_existed") and build.get("previous_artifact_removed") is not True:
            raise ValueError("Unsaved-close reused a prior ROM artifact")
        report["workflow_verified"] = True
    elif workflow["kind"] == "build-recovery":
        required = (
            "seed_artifact_removed",
            "output_directory_fixture_created",
            "failed_build_observed",
            "no_regular_artifact_after_failure",
            "fixture_removed_nonrecursively",
        )
        if any(evidence.get(key) is not True for key in required):
            raise ValueError("Build recovery lacks the actual controlled failure and its cleanup")
        diagnostics = evidence.get("failure_diagnostics", [])
        if not any(d.get("severity") == "error" and d.get("message") for d in diagnostics):
            raise ValueError("Build recovery did not retain the actual failure diagnostic")
        before, expected_state = evidence.get("before"), evidence.get("expected")
        if not isinstance(before, dict) or not isinstance(expected_state, dict) or before == expected_state:
            raise ValueError("Build recovery lacks its exact fixed edit")
        if any(evidence.get(key) != expected_state for key in ("before_failure", "after_failure", "reopened")):
            raise ValueError("Build failure/recovery lost the exact edited state")
        builds = report.get("workflow_builds", [])
        if [build.get("stage") for build in builds] != ["before-failure", "recovered"]:
            raise ValueError("Build recovery requires the seed and fresh recovered builds")
        paths = set()
        for build in builds:
            path = local_file(build.get("path", ""))
            if path in paths:
                raise ValueError("Build recovery requires independent retained artifacts")
            paths.add(path)
            if build.get("sha256") != scenario["expected_sha256"] or sha256_file(path) != scenario["expected_sha256"]:
                raise ValueError("Build recovery ROM differs from its reviewed edited outcome")
            if build.get("previous_artifact_existed") and build.get("previous_artifact_removed") is not True:
                raise ValueError("Build recovery reused a previous output")
        report["workflow_verified"] = True
    elif workflow["kind"] == "editor":
        tool = workflow["tool"]
        controls = {
            "fill": "fill",
            "delete-object": "map.delete-key",
            "reorder-frames": "composition.reorder",
            "note-length": "sequencer.shift-drag",
            "copy-paste": "map.copy-paste-keys",
        }
        if evidence.get("tool") != tool or evidence.get("tool_selected") != controls[tool]:
            raise ValueError("The actual editor tool or keyboard control was not selected")
        before = report.get("semantic_before", {})
        edit = recipe.resolve(scenario["edit"], before)
        if tool == "fill":
            pixels = before["tiles"][edit["tile"]]
            region = reference_fill_region(pixels, edit["x"], edit["y"])
            region_hash = hashlib.sha256(json.dumps(region, separators=(",", ":")).encode()).hexdigest()
            if (
                pixels[edit["y"] * 8 + edit["x"]] != edit["old"]
                or len(region) != edit["region_count"]
                or region_hash != edit["region_sha256"]
            ):
                raise ValueError("The fill precondition differs from its fixed original region")
            if report.get("tile_fill_region") != {"count": len(region), "sha256": region_hash}:
                raise ValueError("The native fill region differs from the independent reference")
            expected_state = copy.deepcopy(before)
            for at in region:
                expected_state["tiles"][edit["tile"]][at] = edit["new"]
        elif tool == "delete-object":
            expected_state = reference_delete_state(before, edit)
        elif tool == "reorder-frames":
            expected_state = reference_reorder_state(before, edit)
        elif tool == "note-length":
            expected_state = reference_note_duration_state(before, edit)
        else:
            preparation = edit.get("delete_before_paste")
            if preparation is not None:
                recorded = report.get("paste_preparation", {})
                if recorded.get("edit") != preparation or recorded.get("undo_redo_verified") is not True:
                    raise ValueError("Paste did not perform and verify its fixed space-making deletion")
                prepared = reference_delete_state(recorded.get("original", {}), preparation)
                if any(recorded.get(key) != prepared for key in ("expected", "after")) or before != prepared:
                    raise ValueError("Paste preparation changed unrelated data or differs from the copy starting state")
            elif report.get("paste_preparation") is not None:
                raise ValueError("An undeclared preparatory deletion cannot precede paste")
            expected_state = reference_paste_state(before, edit)
            guard = report.get("clipboard_guard", {})
            if (
                report.get("copied_payload") != edit["payload"]
                or guard.get("snapshot_saved") is not True
                or (guard.get("restored"), guard.get("newer_content_preserved")) not in ((True, False), (False, True))
            ):
                raise ValueError("Copy/paste lacks the exact copied payload or did not preserve the owner's clipboard")
        if not report.get("undo_redo_verified") or any(
            report.get(key) != expected_state for key in ("semantic_expected", "semantic_after", "semantic_reopened")
        ):
            raise ValueError("Editor operation changed unrelated data or did not preserve the exact reopened state")
        builds = report.get("workflow_builds", [])
        if len(builds) != 1 or builds[0].get("stage") != "edited":
            raise ValueError("Fill requires one fresh final build")
        build = builds[0]
        if (
            build.get("sha256") != report["actual_sha256"]
            or sha256_file(local_file(build.get("path", ""))) != report["actual_sha256"]
        ):
            raise ValueError("Fill retained ROM differs from the fresh artifact")
        if build.get("previous_artifact_existed") and build.get("previous_artifact_removed") is not True:
            raise ValueError("Fill reused a prior artifact")
        report["workflow_verified"] = True
    else:
        if evidence.get("exported_through_menu") is not True or evidence.get("confirmation_handled") is not True:
            raise ValueError("IPS was not exported through the normal GUI flow")
        patch = local_file(evidence.get("ips_path", ""))
        digest = sha256_file(patch)
        if digest != evidence.get("ips_sha256"):
            raise ValueError("The exported IPS file changed after GUI confirmation")
        patched = apply_ips(rom.read_bytes(), patch.read_bytes())
        artifact = local_file(report.get("artifact_path", ""))
        if patched != artifact.read_bytes() or hashlib.sha256(patched).hexdigest() != report["actual_sha256"]:
            raise ValueError("The independently applied IPS differs from the fresh GUI-built ROM")
        report["ips_verification"] = {
            "method": "independent IPS record applier, exact bytes and SHA-256",
            "ips_sha256": digest,
            "patched_sha256": hashlib.sha256(patched).hexdigest(),
            "patched_size": len(patched),
            "matches_built_rom": True,
        }
        report["workflow_verified"] = True


def find_rom(roms: Path, expected_sha256: str) -> Path:
    """Find one content match below roms, ignoring names and extensions."""
    root = roms.resolve()
    if not root.is_dir():
        raise InputError(f"The ROM folder does not exist: {root}")
    matches = []
    unreadable = []
    for path in sorted(root.rglob("*")):
        # A link can point outside the folder the owner explicitly supplied.
        if path.is_symlink() or not path.is_file():
            continue
        try:
            path.resolve().relative_to(root)
            digest = sha256_file(path)
        except (OSError, ValueError) as error:
            unreadable.append(f"{path}: {error}")
            continue
        if digest == expected_sha256:
            matches.append(path)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        locations = ", ".join(str(path) for path in matches)
        raise InputError(
            f"The required ROM SHA-256 {expected_sha256} is ambiguous; "
            f"{len(matches)} files have exactly that content: {locations}"
        )
    detail = f" Unreadable files: {'; '.join(unreadable)}" if unreadable else ""
    raise InputError(f"No file below {root} has the required ROM SHA-256 {expected_sha256}.{detail}")


def validate_output_directory(path: Path) -> Path:
    """Private artifacts may use a checkout's ignored build tree only."""
    resolved = path.resolve()
    for parent in (resolved, *resolved.parents):
        metadata = parent / ".git"
        checkout = metadata.is_dir() and (metadata / "HEAD").is_file()
        if metadata.is_file():
            try:
                checkout = metadata.read_text(encoding="utf-8").startswith("gitdir:")
            except (OSError, UnicodeError):
                # Unreadable metadata is not evidence that private output is safe.
                checkout = True
        if checkout:
            if not resolved.is_relative_to(parent / "build"):
                raise ValueError("--out inside a Git checkout must be below its build/ directory")
    return resolved


def new_run_directory(out: Path, identifier: str) -> Path:
    """Reserve a unique directory without deleting or reusing an earlier run."""
    # Both a suite and its case reserve a directory. Leave room for the
    # deepest native assembler include, not just the source working directory.
    # Full identities and UTC timestamps remain in reports rather than being
    # repeated in every component of a Windows build path.
    label = identifier[:8].rstrip("._-") or "run"
    path = out.resolve() / f"{label}-{uuid.uuid4().hex[:12]}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def kit_source_root(kit: Path) -> Path:
    """Locate Python modules in a checkout or a flat installed Kit."""
    return kit / "src" if (kit / "src").is_dir() else kit


def resource_root(studio: Path) -> Path:
    if sys.platform == "darwin":
        resources = studio / "Contents/Resources"
        if studio.parts[-2:] == ("Contents", "MacOS"):
            resources = studio.parent / "Resources"
        if (resources / "kit/rltool.py").is_file():
            return resources
    return studio


def packaged(studio: Path) -> bool:
    return (resource_root(studio) / "kit/rltool.py").is_file()


def playtest_mame(studio: Path) -> Path:
    # The macOS package also uses consoles.exe for the cross-platform Kit layout.
    name = "consoles.exe" if os.name == "nt" or sys.platform == "darwin" else "consoles"
    mame = resource_root(studio) / "mame" / name
    if not packaged(studio) and os.environ.get("RETROLARIUM_MAME"):
        mame = Path(os.environ["RETROLARIUM_MAME"]).resolve()
    if not mame.is_file():
        raise ValueError("Playtest requires bundled MAME or RETROLARIUM_MAME for a source build")
    return mame


def effective_kit(studio: Path, selected_kit: Path) -> Path:
    """Use exactly the Kit that Studio will use for this invocation."""
    return (resource_root(studio) / "kit" if packaged(studio) else selected_kit).resolve()


def studio_executable(studio: Path) -> Path:
    name = "retrolarium-gui-regression.exe" if os.name == "nt" else "retrolarium-gui-regression"
    primary = studio / name
    candidates = []
    if sys.platform == "darwin":
        # Prefer the current bundle over a stale pre-bundle build executable.
        candidates.extend(
            (
                studio / f"{name}.app" / "Contents/MacOS" / name,
                studio / "Contents/MacOS" / name,
                studio / ".cmake-build" / f"{name}.app" / "Contents/MacOS" / name,
            )
        )
    candidates.extend((primary, studio / ".cmake-build" / name))
    for configuration in ("Release", "RelWithDebInfo", "MinSizeRel", "Debug"):
        candidates.extend(
            (
                studio / configuration / name,
                studio / ".cmake-build" / configuration / name,
            )
        )
    return next((path for path in candidates if path.is_file()), primary)


def build_core_executable(studio: Path) -> Path | None:
    """Find only the Core CLI belonging to the selected CMake Studio build."""
    name = "rlcore.exe" if os.name == "nt" else "rlcore"
    configurations = ("Release", "RelWithDebInfo", "MinSizeRel", "Debug")
    roots = [studio, studio / ".cmake-build"]
    if studio.name in configurations:
        roots.append(studio.parent)
    for root in roots:
        for folder in (root / "retrolarium_core", *(root / "retrolarium_core" / item for item in configurations)):
            candidate = folder / name
            if candidate.is_file():
                return candidate.resolve()
    return None


def environment(
    studio: Path,
    home: Path,
    scratch: Path,
    kit: Path | None = None,
    source_archive: Path | None = None,
) -> dict[str, str]:
    """Isolate Studio, Kit, settings, caches and temporary compiler files."""
    env = dict(os.environ)
    env["RETROLARIUM_AUDIO_PREVIEW_SILENT"] = "1"
    home = home.resolve()
    scratch = scratch.resolve()
    values = {
        "RETROLARIUM_STUDIO_HOME": home,
        "RETROLARIUM_SETTINGS": home / "kit-settings.json",
        "RETROLARIUM_VERIFIED_HOME": home / "verified",
        "HOME": home,
        "USERPROFILE": home,
        "APPDATA": home / "AppData/Roaming",
        "LOCALAPPDATA": home / "AppData/Local",
        "XDG_CONFIG_HOME": home / ".config",
        "XDG_CACHE_HOME": home / ".cache",
        "XDG_DATA_HOME": home / ".local/share",
        "TEMP": scratch,
        "TMP": scratch,
        "TMPDIR": scratch,
    }
    for key, value in values.items():
        env[key] = str(value)
    for key in (
        "RETROLARIUM_TEST_HOOKS",
        "RETROLARIUM_UNVERIFIED_GAMES",
        "RETROLARIUM_ALLOW_REPOSITORY_SCRIPTS",
        "RETROLARIUM_GAMES_SOURCE",
    ):
        env.pop(key, None)
    if packaged(studio):
        # Package acceptance uses bundled tools, never a source checkout.
        env.pop("RETROLARIUM_DEV", None)
        env.pop("RETROLARIUM_KIT", None)
    else:
        env["RETROLARIUM_DEV"] = "1"
        env["RETROLARIUM_KIT"] = str((kit or KIT_ROOT) / "rltool.py")
        if not env.get("RETROLARIUM_CORE"):
            core = build_core_executable(studio)
            if core is not None:
                env["RETROLARIUM_CORE"] = str(core)
    if source_archive is not None:
        # Only an explicit CLI choice may restore this override. Kit still
        # compares the complete unpacked tree with the scenario's pinned hash.
        env["RETROLARIUM_GAMES_SOURCE"] = str(source_archive.resolve())
    return env


def terminate_process_tree(process: subprocess.Popen) -> None:
    """Stop only the process tree created for this invocation."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_process(executable: Path, scenario: Path, run_dir: Path, env: dict[str, str], timeout: int) -> dict:
    options = {}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    started = time.monotonic()
    # File-backed logs cannot keep communicate() waiting on inherited pipes.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            [str(executable), "--scenario", str(scenario)],
            cwd=run_dir,
            env=env,
            stdout=output,
            stderr=errors,
            **options,
        )

        def stop():
            try:
                terminate_process_tree(process)
            except (OSError, subprocess.SubprocessError):
                if process.poll() is None:
                    process.kill()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass

        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            stop()
        except KeyboardInterrupt:
            stop()
            raise
        output.seek(0)
        errors.seek(0)
        limit = 16 * 1024 * 1024
        stdout, stderr = output.read(limit + 1), errors.read(limit + 1)
        truncated = len(stdout) > limit or len(stderr) > limit
        return {
            "exit": process.returncode,
            "timed_out": timed_out,
            "wall_seconds": round(time.monotonic() - started, 3),
            "stdout": stdout[:limit].decode("utf-8", errors="replace"),
            "stderr": stderr[:limit].decode("utf-8", errors="replace"),
            "logs_truncated": truncated,
        }


def file_evidence(path: Path) -> dict:
    evidence = {"path": str(path), "exists": path.is_file()}
    try:
        if evidence["exists"]:
            evidence.update(size=path.stat().st_size, sha256=sha256_file(path))
    except OSError as error:
        # Diagnostics must not replace the process's original failure if an
        # executable becomes unreadable while its identity is being recorded.
        evidence["read_error"] = f"{type(error).__name__}: {error}"
    return evidence


def git_identity(path: Path) -> dict:
    identity = {"path": str(path), "commit": None, "changes": []}
    if not (path / ".git").exists():
        return identity
    try:
        head = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        status = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain", "--untracked-files=all"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if head.returncode == 0:
            identity["commit"] = head.stdout.strip()
        if status.returncode == 0:
            identity["changes"] = status.stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired) as error:
        identity["error"] = str(error)
    return identity


def studio_version() -> str | None:
    try:
        text = (STUDIO_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r"project\s*\(\s*RetrolariumStudio\s+VERSION\s+([^\s\)]+)", text, re.S)
    return match.group(1) if match else None


def read_json(path: Path) -> dict | list | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def toolchain_evidence(kit: Path) -> dict:
    base = kit_source_root(kit) / "retrolarium_kit/core/toolchains"
    manifest_path = base / "manifest.json"
    manifest = read_json(manifest_path)
    system = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}.get(
        platform.system(), platform.system().lower()
    )
    machine = platform.machine().lower()
    architecture = {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64", "i386": "x86", "i686": "x86"}.get(
        machine, machine
    )
    host = f"{system}-{architecture}"
    evidence = {"manifest": file_evidence(manifest_path), "release": None, "host": host, "suites": {}}
    if isinstance(manifest, dict):
        evidence["release"] = manifest.get("release")
        components = manifest.get("components", {})
        for suite, specification in manifest.get("suites", {}).items():
            entries = []
            for name in specification.get("components", []):
                component = components.get(name, {})
                files = []
                for item in component.get("hosts", {}).get(host, {}).get("files", []):
                    if item.get("executable"):
                        files.append(
                            dict(file_evidence(base / item["package_path"]), expected_sha256=item.get("sha256"))
                        )
                entries.append(
                    dict(id=name, version=component.get("version"), source=component.get("source"), executables=files)
                )
            evidence["suites"][suite] = entries
    # Retain the original report field for existing report consumers.
    evidence["nes_components"] = evidence["suites"].get("nes", [])
    return evidence


def provenance(studio: Path, kit: Path) -> dict:
    package_root = kit.parent if (kit.parent / "BUILD-INFO.json").is_file() else studio
    native_path = package_root / "BUILD-INFO.json"
    info_path = package_root / "BUILD-INFO.txt"
    try:
        build_info = info_path.read_text(encoding="utf-8-sig") if info_path.is_file() else None
    except OSError as error:
        build_info = f"Could not read: {error}"
    return {
        "studio": {
            "path": str(studio),
            "kind": "packaged" if packaged(studio) else "source",
            "source_version": studio_version(),
            "executable": file_evidence(studio_executable(studio)),
            "native_helpers": {
                name: file_evidence(
                    studio_executable(studio).parent / "tools" / (name + (".exe" if os.name == "nt" else ""))
                )
                for name in ("rlcore", "retrolarium-flicky-level-writer")
            },
            "build_info_json": read_json(native_path),
            "build_info_json_file": file_evidence(native_path),
            "build_info": file_evidence(info_path),
            "build_info_text": build_info,
        },
        "sources": {
            "studio": git_identity(STUDIO_ROOT),
            "kit": git_identity(kit),
            "core": git_identity(CORE_ROOT),
            "core_pin": (STUDIO_ROOT / ".github/core-ref").read_text(encoding="utf-8").strip()
            if (STUDIO_ROOT / ".github/core-ref").is_file()
            else None,
        },
        "toolchains": toolchain_evidence(kit),
    }


def write_reports(run_dir: Path, report: dict) -> None:
    report["finished_at"] = utc_now()
    (run_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    status = str(report.get("status", "FAIL"))
    reason = str(report.get("stop_reason", ""))
    hashes = "".join(
        f"<tr><th>{html.escape(label)}</th><td><code>{html.escape(str(report.get(key) or '—'))}</code></td></tr>"
        for key, label in (
            ("input_sha256", "Input ROM SHA-256"),
            ("expected_sha256", "Approved output SHA-256"),
            ("actual_sha256", "Actual output SHA-256"),
        )
    )
    shots = []
    for shot in report.get("screenshots", []):
        name = str(shot.get("file", ""))
        if Path(name).name == name and (run_dir / name).is_file():
            shots.append(
                f'<figure><a href="{html.escape(name)}"><img loading="lazy" src="{html.escape(name)}"></a>'
                f"<figcaption>{html.escape(str(shot.get('step', name)))}</figcaption></figure>"
            )
    sections = []
    for title, value in (
        ("Studio messages", report.get("studio_messages", [])),
        ("Build log", report.get("build_log", "")),
        ("stdout", report.get("process", {}).get("stdout", "")),
        ("stderr", report.get("process", {}).get("stderr", "")),
        ("Events", report.get("events", [])),
        ("Executables after process exit", report.get("executables_after_process", {})),
        ("Provenance and toolchains", report.get("provenance", {})),
        ("Game source", report.get("game_source", {})),
        ("Display acceptance", report.get("display_acceptance", {})),
    ):
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
        sections.append(f"<details><summary>{html.escape(title)}</summary><pre>{html.escape(text)}</pre></details>")
    page = (
        "<!doctype html><html lang=en><meta charset=utf-8>"
        f"<title>{html.escape(status)} — Studio GUI regression</title><style>"
        "body{font:14px system-ui;background:#16181b;color:#ddd;margin:24px;max-width:1400px}"
        f".status{{font-size:24px;font-weight:700;color:{'#8bd49c' if status == 'PASS' else '#e5b567' if status in ('BASELINE_PENDING', 'INSPECTED') else '#ef8b8b'}}}"
        "table{border-collapse:collapse}th,td{text-align:left;padding:6px 12px;border-bottom:1px solid #333}"
        "code,pre{font-family:Consolas,monospace;overflow-wrap:anywhere}pre{white-space:pre-wrap;background:#101214;padding:12px}"
        "details{margin:12px 0}summary{cursor:pointer;font-weight:600}.gallery{display:flex;flex-wrap:wrap;gap:12px}"
        "figure{margin:0;max-width:600px}img{max-width:600px;border:1px solid #444}figcaption{color:#aaa}a{color:#8bf}"
        "</style><h1>Studio real-widget GUI regression</h1>"
        f'<p class="status">{html.escape(status)}</p><p>{html.escape(reason)}</p>'
        f"<p>Last step: {html.escape(str(report.get('last_step') or '—'))}</p>"
        f"<table>{hashes}</table><div class=gallery>{''.join(shots)}</div>{''.join(sections)}</html>"
    )
    (run_dir / "report.html").write_text(page, encoding="utf-8", newline="\n")


def environment_report(env: dict[str, str]) -> dict:
    keys = (
        "RETROLARIUM_STUDIO_HOME",
        "RETROLARIUM_SETTINGS",
        "RETROLARIUM_VERIFIED_HOME",
        "RETROLARIUM_DEV",
        "RETROLARIUM_KIT",
        "RETROLARIUM_CORE",
        "RETROLARIUM_AUDIO_PREVIEW_SILENT",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "TEMP",
        "TMP",
        "TMPDIR",
    )
    result = {key: env[key] for key in keys if key in env}
    for key in (
        "RETROLARIUM_TEST_HOOKS",
        "RETROLARIUM_UNVERIFIED_GAMES",
        "RETROLARIUM_ALLOW_REPOSITORY_SCRIPTS",
        "RETROLARIUM_GAMES_SOURCE",
    ):
        result[key] = env.get(key, "<absent>")
    return result


def layout_verification_complete(report: dict) -> bool:
    checks = report.get("library_layout_checks", [])
    return (
        report.get("library_layout_contract") == 2
        and isinstance(checks, list)
        and all(
            isinstance(check, dict) and check.get("overlap_free") is True and not check.get("error") for check in checks
        )
    )


def presentation_verification_complete(report: dict) -> bool:
    project = report.get("scenario", {}).get("project", {})
    palette = project.get("kind") == "palettes" or project.get("editor") == "PaletteEditor"
    return layout_verification_complete(report) and (not palette or report.get("palette_presentation_verified") is True)


def validate_result(
    report: dict,
    process: dict,
    expected: str | None,
    rom: Path,
    run_dir: Path,
    inspect: bool = False,
    artifact_size: int | None = None,
    scenario: dict | None = None,
) -> None:
    """Cross-check the native result, process status, input and optional artifact."""
    try:
        if sha256_file(rom) != report["input_sha256"]:
            report.update(
                status="FAIL",
                stop_reason="The input ROM changed during the GUI regression.",
            )
            return
    except OSError as error:
        report.update(
            status="FAIL",
            stop_reason=f"The input ROM could not be re-read after the run: {error}",
        )
        return
    if process["timed_out"]:
        report.update(
            status="FAIL",
            stop_reason="The GUI regression exceeded the runner process timeout.",
        )
        return
    status = report.get("status")
    if status not in (("INSPECTED", "FAIL") if inspect else ("PASS", "FAIL", "BASELINE_PENDING")):
        report.update(
            status="FAIL",
            stop_reason=f"Studio produced no valid result.json status (got {status!r}).",
        )
        return
    if process["exit"] != STATUS_EXIT[status]:
        report.update(
            status="FAIL",
            stop_reason=f"Result status {status} disagrees with process exit code {process['exit']}.",
        )
        return
    if status == "INSPECTED":
        if expected is not None or report.get("actual_sha256") or not report.get("inventory"):
            report.update(status="FAIL", stop_reason="Invalid read-only inspection report")
        return
    actual = report.get("actual_sha256")
    if status in ("PASS", "BASELINE_PENDING") and (not isinstance(actual, str) or not SHA256.fullmatch(actual)):
        report.update(
            status="FAIL",
            stop_reason="A completed build did not report a valid actual SHA-256.",
        )
        return
    if status == "PASS" and (expected is None or actual != expected):
        report.update(
            status="FAIL",
            stop_reason="PASS was reported without a matching approved SHA-256.",
        )
        return
    if status == "BASELINE_PENDING" and expected is not None:
        report.update(
            status="FAIL",
            stop_reason="BASELINE_PENDING was reported although an approved hash exists.",
        )
        return
    artifact_value = report.get("artifact_path")
    if artifact_value:
        artifact = Path(artifact_value).resolve()
        try:
            relative_to_run(artifact, run_dir)
            artifact_digest = sha256_file(artifact)
            actual_size = artifact.stat().st_size
        except (OSError, ValueError) as error:
            report.update(
                status="FAIL",
                stop_reason=f"The reported artifact is not readable inside this run: {error}",
            )
            return
        if artifact_size is not None and actual_size != artifact_size:
            report.update(
                status="FAIL", stop_reason=f"Built ROM container has {actual_size} bytes; expected {artifact_size}."
            )
            return
        if artifact_digest != actual:
            report.update(
                status="FAIL",
                stop_reason="The runner's artifact SHA-256 differs from Studio's result.",
            )
    elif artifact_size is not None and status in ("PASS", "BASELINE_PENDING"):
        report.update(status="FAIL", stop_reason="No ROM artifact was reported to check its declared container size.")

    if report.get("status") in ("PASS", "BASELINE_PENDING") and not presentation_verification_complete(report):
        report.update(
            status="FAIL",
            stop_reason="The native report lacks successful library geometry or visible palette verification.",
        )

    if report.get("status") in ("PASS", "BASELINE_PENDING"):
        try:
            verify_workflow_result(report, scenario or report.get("scenario", {}), rom, run_dir)
        except (OSError, ValueError, KeyError, TypeError) as error:
            report.update(status="FAIL", stop_reason=f"Workflow verification failed: {error}")


VERIFY_GAME_SOURCE_PYTHON = r"""
import json
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
from retrolarium_kit.core import repository_trust

root = Path(sys.argv[2])
marker = repository_trust.read_marker(root)
if marker is None:
    raise RuntimeError(f"the selected Kit has no current verification record for {root}")
verified = repository_trust.verify_scripts(root)
if verified is None or verified != marker:
    raise RuntimeError("the prepared repository did not pass the selected Kit's script verification")
print(json.dumps({
    "record_path": str(repository_trust.record_path(root)),
    "root": marker["root"],
    "game": marker["game"],
    "repository": marker["repository"],
    "commit": marker["commit"],
    "content_sha256": marker["content_sha256"],
    "url": marker["url"],
    "script_count": len(marker["scripts"]),
    "scripts_sha256": repository_trust.scripts_digest(marker["scripts"]),
}))
"""


def verify_game_source(kit: Path, repository: Path, scenario: dict, env: dict[str, str]) -> dict:
    """Verify Kit's full-download record and current scripts against the scenario pin."""
    kit = kit.resolve()
    repository = repository.resolve()
    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                VERIFY_GAME_SOURCE_PYTHON,
                str(kit_source_root(kit)),
                str(repository),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"Could not run the selected Kit's source verification: {error}") from error
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "no diagnostic output"
        raise RuntimeError(f"The selected Kit refused the prepared game source: {detail}")
    try:
        evidence = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"The selected Kit returned invalid source-verification JSON: {error}") from error
    expected = {
        "game": scenario["game"],
        "repository": scenario["source"]["repository"],
        "commit": scenario["source"]["commit"],
        "content_sha256": scenario["source"]["content_sha256"],
    }
    for key, pinned in expected.items():
        if evidence.get(key) != pinned:
            raise RuntimeError(
                f"Prepared game-source {key} is {evidence.get(key)!r}, but the scenario pins {pinned!r}."
            )
    record = Path(evidence["record_path"]).resolve()
    try:
        relative_to_run(record, Path(env["RETROLARIUM_VERIFIED_HOME"]))
    except ValueError as error:
        raise RuntimeError(f"The Kit verification record is outside this run's isolated home: {record}") from error
    return {
        "method": "selected Kit read_marker + verify_scripts",
        "kit": str(kit),
        "repository_root": evidence["root"],
        "game": evidence["game"],
        "repository": evidence["repository"],
        "commit": evidence["commit"],
        "content_sha256": evidence["content_sha256"],
        "url": evidence["url"],
        "record": file_evidence(record),
        "script_count": evidence["script_count"],
        "scripts_sha256": evidence["scripts_sha256"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--roms",
        type=Path,
        required=True,
        help="only this folder is searched, by content",
    )
    parser.add_argument("--scenario", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=STUDIO_ROOT / "build/gui-regression")
    parser.add_argument("--studio", type=Path, default=STUDIO_ROOT / "build/win-amd64")
    parser.add_argument("--kit", type=Path, default=KIT_ROOT, help="Kit checkout for a source build")
    parser.add_argument(
        "--source-archive",
        type=Path,
        help="explicit local source ZIP; Kit still verifies its complete unpacked content",
    )
    parser.add_argument("--display-profile", type=Path, help="Explicit local display acceptance profile JSON")
    parser.add_argument("--timeout", type=int, default=2400, help="whole GUI process timeout in seconds")
    parser.add_argument(
        "--inspect", action="store_true", help="Read-only tab/document inventory; exit 4, never a regression PASS"
    )
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    try:
        args.out = validate_output_directory(args.out)
    except ValueError as error:
        parser.error(str(error))
    scenario = None
    run_dir = None
    try:
        scenario = load_scenario(args.scenario)
        display_profile = display_profiles.load_profile(args.display_profile) if args.display_profile else None
        if args.inspect != (scenario["edit"].get("operation") == "inspect"):
            raise ValueError("--inspect must be supplied exactly for an inspection scenario")
        if args.inspect and scenario["expected_sha256"] is not None:
            raise ValueError("An inspection cannot approve or compare an output baseline")
        studio = args.studio.resolve()
        kit = effective_kit(studio, args.kit)
        source_archive = args.source_archive.resolve() if args.source_archive else None
        run_dir = new_run_directory(args.out, scenario["id"])
        report = {
            "status": "FAIL",
            "last_step": "initialize isolated run",
            "stop_reason": "The run did not complete.",
            "input_sha256": scenario["input_sha256"],
            "expected_sha256": scenario["expected_sha256"],
            "actual_sha256": None,
            "started_at": utc_now(),
            "run_directory": str(run_dir),
            "scenario_path": str(args.scenario.resolve()),
            "scenario_id": scenario["id"],
            "game_source": dict(scenario["source"]),
            "provenance": provenance(studio, kit),
        }
        if source_archive is not None:
            report["game_source"]["archive"] = file_evidence(source_archive)
            report["game_source"]["network_download_covered"] = False
            if not source_archive.is_file():
                raise RuntimeError(f"The explicit source archive is not a file: {source_archive}")
        home = run_dir / "home"
        scratch = run_dir / "tmp"
        for path in (
            home,
            scratch,
            home / "Documents",
            home / "AppData/Roaming",
            home / "AppData/Local",
            home / ".config",
            home / ".cache",
            home / ".local/share",
        ):
            path.mkdir(parents=True, exist_ok=True)
        report["last_step"] = "select the unique ROM by content SHA-256"
        try:
            rom = find_rom(args.roms, scenario["input_sha256"])
        except InputError as error:
            report.update(
                status="MISSING_INPUT",
                stop_reason=f"{scenario['revision_name']} ({scenario['revision']}): {error}",
            )
            write_reports(run_dir, report)
            print(f"MISSING_INPUT: {report['stop_reason']}", file=sys.stderr)
            print(f"report: {run_dir / 'report.html'}")
            return STATUS_EXIT["MISSING_INPUT"]

        report["rom_path"] = str(rom)
        effective = dict(scenario)
        effective["rom_path"] = str(rom)
        effective["output"] = str(run_dir)
        if display_profile is not None:
            effective["display_profile"] = display_profile
            report["display_profile_requested"] = display_profile
        effective_path = run_dir / "scenario.effective.json"
        effective_path.write_text(
            json.dumps(effective, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        env = environment(studio, home, scratch, kit, source_archive)
        if scenario.get("workflow", {}).get("kind") == "source-project-roundtrip":
            env["RETROLARIUM_TEST_SILENT"] = "1"
            if scenario.get("playtest"):
                env["RETROLARIUM_MAME"] = str(playtest_mame(studio))
        if display_profile is not None:
            env = display_profiles.profile_environment(env, display_profile)
        report["environment"] = environment_report(env)
        if env.get("RETROLARIUM_CORE"):
            report["configured_core_tool"] = file_evidence(Path(env["RETROLARIUM_CORE"]))
        executable = studio_executable(studio)
        if not executable.is_file():
            raise RuntimeError(f"The opt-in GUI regression executable is missing: {executable}")
        report["last_step"] = "launch the real-widget Studio GUI"
        try:
            process = run_process(executable, effective_path, run_dir, env, args.timeout)
        finally:
            paths = {"gui_driver": executable}
            if env.get("RETROLARIUM_CORE"):
                paths["configured_core"] = Path(env["RETROLARIUM_CORE"])
            helper = (
                executable.parent
                / "tools"
                / ("retrolarium-flicky-level-writer.exe" if os.name == "nt" else "retrolarium-flicky-level-writer")
            )
            paths["flicky_level_writer"] = helper
            report["executables_after_process"] = {name: file_evidence(path) for name, path in paths.items()}
        report["process"] = process
        native = read_json(run_dir / "result.json")
        if not isinstance(native, dict):
            native = {}
        for key, value in native.items():
            if key not in ("status", "stop_reason"):
                report[key] = value
        if native.get("status") is not None:
            report["status"] = native["status"]
        if native.get("stop_reason") is not None:
            report["stop_reason"] = native["stop_reason"]
        if native.get("last_step"):
            report["last_step"] = native["last_step"]
        if native.get("project_path"):
            project = Path(native["project_path"]).resolve()
            report["game_source"]["prepared_project"] = str(project)
            try:
                relative = relative_to_run(project, run_dir)
            except ValueError:
                pass
            else:
                for parent in project.parents[: len(relative.parts)]:
                    descriptor = parent / scenario["source"]["descriptor"]
                    if descriptor.is_file():
                        report["game_source"]["repository_path"] = str(parent)
                        report["game_source"]["descriptor_file"] = file_evidence(descriptor)
                        break
        validate_result(
            report,
            process,
            scenario["expected_sha256"],
            rom,
            run_dir,
            args.inspect,
            scenario.get("artifact_size"),
            scenario=scenario,
        )
        if display_profile is not None and report["status"] in ("PASS", "BASELINE_PENDING"):
            display_profiles.verify_result(report, display_profile)
        if report["status"] in ("PASS", "BASELINE_PENDING", "INSPECTED"):
            report["last_step"] = "verify the prepared source with the selected Kit"
            repository = report["game_source"].get("repository_path")
            if not repository:
                raise RuntimeError("The prepared project has no identifiable pinned repository descriptor.")
            report["game_source"]["verification"] = verify_game_source(kit, Path(repository), scenario, env)
            report["last_step"] = "complete"
    except Exception as error:
        if run_dir is None:
            run_dir = new_run_directory(args.out, scenario["id"] if scenario else "invalid-scenario")
        if "report" not in locals():
            report = {
                "input_sha256": scenario.get("input_sha256") if scenario else None,
                "expected_sha256": scenario.get("expected_sha256") if scenario else None,
                "actual_sha256": None,
                "started_at": utc_now(),
                "run_directory": str(run_dir),
            }
        report.update(status="FAIL", stop_reason=f"{type(error).__name__}: {error}")
        report.setdefault("last_step", "initialize isolated run")
    write_reports(run_dir, report)
    status = report["status"]
    print(
        f"{status}: {report.get('stop_reason', '')}",
        file=sys.stderr if status == "FAIL" else sys.stdout,
    )
    print(f"report: {run_dir / 'report.html'}")
    return STATUS_EXIT.get(status, STATUS_EXIT["FAIL"])


if __name__ == "__main__":
    # Suite logs are UTF-8 even when the parent redirects output through a
    # legacy Windows code page. A report path must not change the exit status.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
