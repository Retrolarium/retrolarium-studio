"""Resolve public edit instructions against private, unmodified GUI evidence."""

from __future__ import annotations

import copy


def validate_transform(instruction):
    if not isinstance(instruction, dict) or set(instruction) != {"kind", "index", "delta"}:
        raise ValueError("A transformation contains only its kind, index and delta")
    if instruction["kind"] not in {"text-codepoint-delta", "hex-byte-delta"}:
        raise ValueError("Unsupported recipe transformation")
    if type(instruction["index"]) is not int or instruction["index"] < 0:
        raise ValueError("A transformation needs a nonnegative index")
    if type(instruction["delta"]) is not int or not -255 <= instruction["delta"] <= 255 or instruction["delta"] == 0:
        raise ValueError("A transformation needs a nonzero bounded delta")


def at(value, path):
    for key in path:
        if isinstance(value, list):
            index = int(key)
            if not 0 <= index < len(value):
                raise ValueError("Recipe index is outside the original semantic state")
            value = value[index]
        else:
            value = value[key]
    return value


def transform(original, instruction):
    validate_transform(instruction)
    index, delta = instruction["index"], instruction["delta"]
    if type(index) is not int or type(delta) is not int or delta == 0 or not isinstance(original, str):
        raise ValueError("A transformation needs an index, a nonzero delta and an original string")
    if instruction["kind"] == "text-codepoint-delta":
        if not 0 <= index < len(original) or not 32 <= ord(original[index]) + delta <= 126:
            raise ValueError("Text transformation must change one printable glyph inside its cell")
        return original[:index] + chr(ord(original[index]) + delta) + original[index + 1 :]
    if instruction["kind"] == "hex-byte-delta":
        parts = original.split(" ")
        if not 0 <= index < len(parts) or len(parts[index]) != 2 or not 0 <= int(parts[index], 16) + delta <= 255:
            raise ValueError("Encoded transformation must change one byte inside its cell")
        parts[index] = f"{int(parts[index], 16) + delta:02X}"
        return " ".join(parts)
    raise ValueError("Unsupported recipe transformation")


def resolve(edit, state):
    edit = copy.deepcopy(edit)
    op = edit["operation"]
    path = None
    if op == "table-cell":
        path = ["cells", edit["row"], edit["column"]]
    elif op in {"tile-pixel", "tile-fill"}:
        path = ["tiles", edit["tile"], edit["y"] * 8 + edit["x"]]
    elif op in {"map-brush-cell", "map-toolbar-cell"}:
        path = ["cells", edit["y"], edit["x"]]
    elif op in {"inspector-field", "composition-inspector"}:
        path = ["fields", edit["field"]]
    elif op == "palette-channel":
        path = ["channels", edit["channel"]]
    elif op == "palette-color":
        path = ["rows", edit["row"], "values", edit["entry"]]
    elif op == "composition-field":
        index = next(i for i, piece in enumerate(state["pieces"]) if piece["id"] == edit["piece"])
        path = ["pieces", index, "label"]
    elif op in {"sequence-note", "sequence-length"}:
        channel = next(i for i, item in enumerate(state["channels"]) if item["id"] == edit["channel"])
        note = next(i for i, item in enumerate(state["channels"][channel]["notes"]) if item["id"] == edit["note"])
        path = ["channels", channel, "notes", note, "length" if op == "sequence-length" else "pitch"]
    if path is not None:
        edit.setdefault("old", at(state, path))
        if "new_transform" in edit and "new" not in edit:
            edit["new"] = transform(at(state, path), edit["new_transform"])
    if "balance_frame" in edit:
        edit.setdefault("balance_old", int(state["frame_sequence"][edit["balance_frame"]]))
    for change in edit.get("state_changes", []):
        change.setdefault("old", at(state, change["path"]))
        if "new_transform" in change and "new" not in change:
            change["new"] = transform(at(state, change["path"]), change["new_transform"])
    for label in edit.get("object_labels", []):
        target = next(item for item in state["objects"] if item["id"] == label["id"])
        label.setdefault("old", target["label"])
    return edit


def public_scenario(document):
    """Convert an existing recipe without changing its reviewed image hashes.

    Text changes become instructions operating on the private input. Byte-diff
    baselines retain locations only; whole-image hashes still pin every byte.
    The conversion is deterministic and idempotent and contains no game data.
    """
    document = copy.deepcopy(document)

    def delta_instruction(before, after, encoded=False):
        a = before.split(" ") if encoded else before
        b = after.split(" ") if encoded else after
        if len(a) != len(b):
            raise ValueError("A text migration must preserve its fixed field width")
        changed = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(changed) != 1:
            raise ValueError("A text migration must describe exactly one reviewed glyph change")
        index = changed[0]
        delta = int(b[index], 16) - int(a[index], 16) if encoded else ord(b[index]) - ord(a[index])
        return {"kind": "hex-byte-delta" if encoded else "text-codepoint-delta", "index": index, "delta": delta}

    def visit(value):
        if isinstance(value, dict):
            edit = value.get("edit")
            if isinstance(edit, dict) and value.get("project", {}).get("kind") == "text" and "old" in edit:
                edit["new_transform"] = delta_instruction(edit["old"], edit.pop("new"))
                for change in edit.get("state_changes", []):
                    if not isinstance(change.get("old"), str) or not isinstance(change.get("new"), str):
                        continue
                    original = change["old"]
                    encoded = bool(original) and all(
                        len(item) == 2 and all(c in "0123456789ABCDEFabcdef" for c in item)
                        for item in original.split(" ")
                    )
                    change["new_transform"] = delta_instruction(original, change.pop("new"), encoded)
            baseline = value.get("baseline")
            if isinstance(baseline, dict):
                if "source_locator" in baseline:
                    baseline["source_locator"] = (
                        "Declared GUI resource and semantic transform; original and edited images pinned by full-file SHA-256"
                    )
                for difference in baseline.get("rom_differences", []):
                    difference.pop("before", None)
                    difference.pop("after", None)
                affected = baseline.get("rom_affected_range", {})
                affected.pop("before_sha256", None)
                affected.pop("after_sha256", None)
            for key in list(value):
                if key in {"old", "balance_old"} or (
                    key.startswith("expected_") and ("byte" in key or key == "expected_position_byte")
                ):
                    del value[key]
                else:
                    visit(value[key])
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(document)
    return document


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Migrate GUI recipes to operation-only public inputs")
    parser.add_argument("--migrate", type=Path, required=True)
    args = parser.parse_args()
    converted = []
    for path in sorted(args.migrate.rglob("*.json")):
        before = json.loads(path.read_text(encoding="utf-8"))
        after = public_scenario(before)
        if before != after:
            converted.append((path, after))
    for path, after in converted:
        path.write_text(json.dumps(after, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"Migrated {len(converted)} public recipe files; reviewed image hashes retained")
