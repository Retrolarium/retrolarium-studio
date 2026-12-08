"""Local acceptance of a maintained source checkout before catalog publication.

Each recipe gets a fresh source copy and Studio project. Private inputs and
native reports are written only below --out; catalog coverage is unchanged.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import run as gui


def source_files(source: Path) -> list[str]:
    if (source / ".git").exists():
        names = subprocess.check_output(["git", "ls-files", "-z"], cwd=source).decode().split("\0")
    else:
        names = [
            str(p.relative_to(source).as_posix())
            for folder in ("generated", "assets", "config", "src")
            if (source / folder).is_dir()
            for p in (source / folder).rglob("*")
            if p.is_file()
        ]
        names += [p.name for p in source.iterdir() if p.is_file()]
    return sorted(
        {
            name
            for name in names
            if name
            and Path(name).suffix.lower() not in {".nes", ".fds", ".rom", ".bin", ".o", ".obj", ".map", ".pyc", ".log"}
            and not any(part in {".retrolarium", "build", "__pycache__"} for part in Path(name).parts)
        }
    )


def verify_roundtrip(report: dict, recipe: dict, run_dir: Path) -> dict:
    if report.get("status") not in {"BASELINE_PENDING", "PASS"} or not report.get("workflow_result", {}).get(
        "complete"
    ):
        raise ValueError(
            f"Native GUI did not complete: {report.get('stop_reason', report.get('reason', report.get('status')))}"
        )
    builds = report.get("workflow_builds", [])
    by_stage = {item["stage"]: item for item in builds}
    stages = {"unmodified", "edited", "after-undo", "after-redo", "after-reopen"}
    if set(by_stage) != stages or len(builds) != 5:
        raise ValueError("Source roundtrip must retain five distinct build stages")
    images = {}
    for stage, item in by_stage.items():
        path = Path(item["path"]).resolve()
        path.relative_to(run_dir.resolve())
        data = path.read_bytes()
        if len(data) != recipe["artifact_size"] or gui.sha256_file(path) != item["sha256"]:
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
    offsets = [i for i, (a, b) in enumerate(zip(images["unmodified"], images["edited"])) if a != b]
    expected_offsets = recipe.get("expected_rom_diff_offsets")
    if expected_offsets is not None and offsets != sorted(expected_offsets):
        raise ValueError("GUI edit changed unexpected ROM bytes")
    return {
        "status": "BASELINE_PENDING",
        "roundtrip_verified": True,
        "actual_sha256": actual,
        "changed_offsets": offsets,
        "baseline_note": "Functional checks passed; this runner never approves a permanent baseline.",
    }


def run_case(args, suite: dict, recipe: dict, destination: Path) -> dict:
    case_dir = destination / recipe["id"]
    case_dir.mkdir()
    repository = case_dir / "repository"
    repository.mkdir()
    identities = {}
    for relative in source_files(args.source):
        source = args.source / relative
        target = repository / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        identities[relative] = gui.sha256_file(target)
    rom_copy = repository / suite["rom_relative"]
    rom_copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.rom, rom_copy)
    if gui.sha256_file(rom_copy) != suite["input_sha256"]:
        raise ValueError("Copied ROM does not match the declared revision")
    native_dir = case_dir / "native"
    native_dir.mkdir()
    native = {
        **recipe,
        "input_sha256": suite["input_sha256"],
        "output": str(native_dir),
        "workflow": {"kind": "source-project-roundtrip"},
        "project_path": str(repository / suite["project_relative"]),
    }
    native_file = case_dir / "scenario.json"
    native_file.write_text(json.dumps(native, indent=2) + "\n", encoding="utf-8")
    home, scratch = case_dir / "home", case_dir / "tmp"
    home.mkdir()
    scratch.mkdir()
    env = gui.environment(args.studio, home, scratch, args.kit)
    env["RETROLARIUM_TEST_SILENT"] = "1"
    if args.toolchains is not None:
        env["RETROLARIUM_TOOLCHAIN_HOME"] = str(args.toolchains.resolve())
    if args.mame is not None:
        env["RETROLARIUM_MAME"] = str(args.mame.resolve())
    cli = args.kit / "rltool.py"
    prepared = subprocess.run(
        [
            sys.executable,
            str(cli),
            "studio",
            "prepare",
            str(repository / suite["descriptor"]),
            "--revision",
            suite["revision"],
            "--rom",
            str(rom_copy),
        ],
        env=env,
        capture_output=True,
        timeout=args.timeout,
    )
    (case_dir / "prepare.stdout").write_bytes(prepared.stdout)
    (case_dir / "prepare.stderr").write_bytes(prepared.stderr)
    if prepared.returncode:
        raise ValueError("Kit preparation failed; see prepare.stderr")
    preparation = json.loads(prepared.stdout)
    if preparation.get("status") != "ready" or not Path(native["project_path"]).is_file():
        raise ValueError("Kit did not prepare a ready source project; see prepare.stdout")
    executable = gui.studio_executable(args.studio)
    exe_sha = gui.sha256_file(executable)
    # Hash source code as well as recording HEAD: integration may be uncommitted.
    kit_files = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "src"], cwd=args.kit
        )
        .decode()
        .split("\0")
    )
    kit_identity = {
        rel: gui.sha256_file(args.kit / rel)
        for rel in sorted(set(filter(None, kit_files)))
        if (args.kit / rel).is_file()
    }
    provenance = {
        "source_root": str(args.source),
        "source_files": identities,
        "rom_sha256": suite["input_sha256"],
        "gui_executable": str(executable),
        "gui_sha256_before": exe_sha,
        "kit_root": str(args.kit),
        "kit_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.kit, text=True).strip(),
        "kit_files": kit_identity,
        "toolchain_manifest_sha256": gui.sha256_file(args.kit / "src/retrolarium_kit/core/toolchains/manifest.json"),
        "core_cli": env.get("RETROLARIUM_CORE"),
        "recipe_sha256": gui.sha256_file(args.suite),
    }
    if provenance["core_cli"]:
        provenance["core_cli_sha256"] = gui.sha256_file(Path(provenance["core_cli"]))
    provenance_file = case_dir / "provenance.json"
    provenance_file.write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    result = gui.run_process(executable, native_file, native_dir, env, args.timeout)
    (case_dir / "process.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    try:
        provenance["gui_sha256_after"] = gui.sha256_file(executable)
    except OSError as error:
        provenance["gui_identity_error"] = str(error)
        raise
    finally:
        provenance_file.write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    if result["timed_out"] or provenance["gui_sha256_after"] != exe_sha:
        raise ValueError("Native GUI timed out or its executable changed")
    report = json.loads((native_dir / "result.json").read_text(encoding="utf-8"))
    if result["exit"] not in (0, 3):
        raise ValueError(f"Native GUI failed: {report.get('stop_reason', report.get('status'))}")
    checked = verify_roundtrip(report, native, native_dir)
    if gui.sha256_file(args.rom) != suite["input_sha256"]:
        raise ValueError("Original ROM changed during acceptance")
    return {"id": recipe["id"], **checked, "directory": str(case_dir)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument("--kit", type=Path, default=gui.KIT_ROOT)
    parser.add_argument("--suite", type=Path, default=Path(__file__).with_name("source_suites") / "nuts_milk_jp.json")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--mame", type=Path)
    parser.add_argument("--toolchains", type=Path, help="optional existing local toolchain cache")
    parser.add_argument("--timeout", type=int, default=1200)
    args = parser.parse_args(argv)
    for key in ("source", "rom", "studio", "kit", "suite", "out"):
        setattr(args, key, getattr(args, key).resolve())
    try:
        args.out = gui.validate_output_directory(args.out)
    except ValueError as error:
        parser.error(str(error))
    suite = json.loads(args.suite.read_text(encoding="utf-8"))
    if not args.rom.is_file() or gui.sha256_file(args.rom) != suite["input_sha256"]:
        print("MISSING_INPUT: supply the exact ROM declared in the suite", file=sys.stderr)
        return 2
    cases = [case for case in suite["cases"] if not args.case or case["id"] in args.case]
    if not cases or set(args.case) - {case["id"] for case in cases}:
        parser.error("unknown or empty case selection")
    if any(case.get("playtest") for case in cases) and (args.mame is None or not args.mame.is_file()):
        parser.error("the Playtest case requires --mame pointing to the local MAME executable")
    # Keep outputs outside the source checkout so later preparation cannot copy them.
    if args.out == args.source or args.source in args.out.parents:
        parser.error("--out must be outside the maintained source checkout")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    destination = args.out / stamp
    destination.mkdir(parents=True)
    results = []
    for case in cases:
        print(f"Running {case['id']}", flush=True)
        try:
            results.append(run_case(args, suite, case, destination))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            results.append({"id": case["id"], "status": "FAIL", "reason": str(error)})
        print(json.dumps(results[-1]), flush=True)
    (destination / "summary.json").write_text(json.dumps({"cases": results}, indent=2) + "\n", encoding="utf-8")
    return 1 if any(item["status"] == "FAIL" for item in results) else 3


if __name__ == "__main__":
    raise SystemExit(main())
