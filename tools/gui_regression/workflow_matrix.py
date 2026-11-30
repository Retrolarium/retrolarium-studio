"""Audit local workflow coverage; private ROMs and evidence never enter public CI."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
from pathlib import Path

import inventory
import run

CHECKS = (
    "unmodified_build_and_edit_undo_build",
    "combined_level_graphics_music",
    "export_apply_ips",
    "editor_fill",
    "editor_delete_map_object",
    "editor_copy_paste_map_object",
    "editor_reorder_animation_frames",
    "editor_change_note_duration",
    "close_unsaved_save",
    "close_unsaved_discard",
    "close_unsaved_cancel",
    "cancel_source_preparation",
    "build_failure_then_success",
)
EDITOR_CHECKS = frozenset(check for check in CHECKS if check.startswith("editor_"))


def check_for_scenario(scenario: dict) -> str:
    workflow = scenario.get("workflow", {})
    kind = workflow.get("kind")
    if kind == "close":
        return "close_unsaved_" + workflow["choice"]
    if kind == "editor":
        return {
            "fill": "editor_fill",
            "delete-object": "editor_delete_map_object",
            "copy-paste": "editor_copy_paste_map_object",
            "reorder-frames": "editor_reorder_animation_frames",
            "note-length": "editor_change_note_duration",
        }[workflow["tool"]]
    return {
        "roundtrip": "unmodified_build_and_edit_undo_build",
        "combined": "combined_level_graphics_music",
        "ips": "export_apply_ips",
        "source-cancel": "cancel_source_preparation",
        "build-recovery": "build_failure_then_success",
    }[kind]


def source_digest(path: Path) -> str:
    """Normalize source line endings so native-capability reviews travel across hosts."""
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def validate_not_applicable(check: str, decision: dict) -> None:
    if check not in EDITOR_CHECKS:
        raise ValueError("Common workflows cannot be hidden as not applicable")
    if not isinstance(decision, dict) or decision.get("reviewed") is not True or not decision.get("reason", "").strip():
        raise ValueError("Not applicable requires an explicit reviewed capability reason")
    evidence = decision.get("source_evidence")
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("Not applicable requires current native implementation evidence")
    for item in evidence:
        path = (run.STUDIO_ROOT / item["file"]).resolve()
        path.relative_to(run.STUDIO_ROOT.resolve())
        if path.suffix not in (".cpp", ".hpp") or source_digest(path) != item.get("sha256"):
            raise ValueError("The not-applicable source evidence changed and needs review")


def load_matrix(path: Path, catalog: dict) -> dict:
    matrix = json.loads(path.read_text(encoding="utf-8"))
    if matrix.get("schema") != "retrolarium.gui-workflow-matrix" or matrix.get("schema_version") != 1:
        raise ValueError("unsupported GUI workflow matrix")
    if len(matrix.get("checks", [])) != len(CHECKS) or set(matrix["checks"]) != set(CHECKS):
        raise ValueError("The workflow matrix must retain every required check")
    supported = {(game, rev["id"]): rev for game, source in catalog["games"].items() for rev in source["revisions"]}
    declared = [(row["game"], row["revision"]) for row in matrix["revisions"]]
    if len(set(declared)) != len(declared) or set(declared) != set(supported):
        raise ValueError("The workflow matrix must retain every catalog revision exactly once")
    identifiers = set()
    for row in matrix["revisions"]:
        source = catalog["games"][row["game"]]
        pin = {key: source[key] for key in ("repository", "commit", "content_sha256")}
        if row["input_sha256"] != supported[row["game"], row["revision"]]["sha256"] or row.get("source") != pin:
            raise ValueError("Workflow input or source pin differs from the current catalog")
        if set(row["checks"]) != set(CHECKS):
            raise ValueError("Each revision must declare every required check")
        for check, entry in row["checks"].items():
            if not isinstance(entry, dict) or set(entry) - {"scenario", "not_applicable"}:
                raise ValueError("Workflow declarations cannot contain runtime results")
            name = entry.get("scenario")
            decision = entry.get("not_applicable")
            if decision is not None:
                if name is not None:
                    raise ValueError("A workflow cannot be both a scenario and not applicable")
                validate_not_applicable(check, decision)
            if name is None:
                continue
            recipe = (path.parent / name).resolve()
            recipe.relative_to(path.parent.resolve())
            scenario = run.load_scenario(recipe)
            if (scenario["game"], scenario["revision"]) != (row["game"], row["revision"]) or scenario[
                "input_sha256"
            ] != row["input_sha256"]:
                raise ValueError("Workflow scenario belongs to another exact revision")
            if any(scenario["source"][key] != value for key, value in pin.items()):
                raise ValueError("Workflow scenario source differs from its current catalog pin")
            if check_for_scenario(scenario) != check or scenario.get("coverage_check", check) != check:
                raise ValueError("A different workflow cannot substitute for the required check")
            if scenario["id"] in identifiers:
                raise ValueError("Workflow scenario IDs must be unique across the matrix")
            identifiers.add(scenario["id"])
    return matrix


def audit(path: Path, matrix: dict, inputs: dict, reports: list) -> dict:
    rows = []
    for row in matrix["revisions"]:
        matches = inputs.get(row["input_sha256"], [])
        checks = {}
        for check, entry in row["checks"].items():
            name = entry.get("scenario")
            if entry.get("not_applicable") is not None:
                checks[check] = dict(
                    status="NOT_APPLICABLE", reason=entry["not_applicable"]["reason"], runtime_pass=False
                )
            elif name is None:
                checks[check] = dict(status="NOT_IMPLEMENTED", runtime_pass=False)
            else:
                scenario = run.load_scenario(path.parent / name)
                passes = inventory.clean_passes(scenario, reports)
                status = (
                    "BASELINE_PENDING"
                    if scenario["expected_sha256"] is None
                    else "PASS"
                    if len(passes) >= 3
                    else "RUNS_REQUIRED"
                )
                checks[check] = dict(
                    status=status,
                    scenario_id=scenario["id"],
                    clean_passes=len(passes),
                    reports=passes,
                    runtime_pass=status == "PASS",
                    expected_sha256=scenario["expected_sha256"],
                    failed_attempts=inventory.failed_attempts(scenario["id"], reports),
                )
        ready = all(check["status"] in ("PASS", "NOT_APPLICABLE") for check in checks.values())
        status = (
            "MISSING_INPUT"
            if not matches
            else "AMBIGUOUS_INPUT"
            if len(matches) != 1
            else "COMPLETE"
            if ready
            else "INCOMPLETE"
        )
        rows.append(dict(game=row["game"], revision=row["revision"], status=status, checks=checks, rom_matches=matches))
    complete = sum(row["status"] == "COMPLETE" for row in rows)
    return dict(
        status="COMPLETE" if rows and complete == len(rows) else "INCOMPLETE",
        revisions=rows,
        complete_revisions=complete,
        total_revisions=len(rows),
        historical_failed_attempts=sum(d.get("status") == "FAIL" for _, d in reports),
    )


def read_reports(roots: list[Path]) -> list:
    paths = set()
    for root in roots:
        paths.update([root] if root.is_file() else root.rglob("report.json"))
    return [(path.resolve(), json.loads(path.read_text(encoding="utf-8"))) for path in sorted(paths)]


def write_reports(folder: Path, result: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "coverage.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    rows = []
    for row in result["revisions"]:
        for check, evidence in row["checks"].items():
            values = (row["game"], row["revision"], check, evidence["status"], evidence.get("clean_passes", "—"))
            links = []
            for index, name in enumerate(evidence.get("reports", [])[:3], 1):
                report = Path(name)
                page = report.with_suffix(".html")
                target = page if page.is_file() else report
                links.append(f'<a href="{html.escape(target.resolve().as_uri(), quote=True)}">PASS {index}</a>')
            for failure in evidence.get("failed_attempts", []):
                report = Path(failure["report"])
                page = report.with_suffix(".html")
                target = page if page.is_file() else report
                links.append(
                    f'<a href="{html.escape(target.resolve().as_uri(), quote=True)}">Historical FAIL</a>: '
                    + html.escape(failure["reason"])
                )
            detail = html.escape(evidence.get("reason", ""))
            if links:
                detail += "<br>".join(links)
            rows.append(
                "<tr>"
                + "".join("<td>" + html.escape(str(value)) + "</td>" for value in values)
                + "<td>"
                + detail
                + "</td></tr>"
            )
    page = (
        "<!doctype html><meta charset=utf-8><title>Local GUI workflow matrix</title>"
        "<style>body{font:15px system-ui;margin:24px}table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:7px}</style>"
        f"<h1>{result['status']}: {result['complete_revisions']}/{result['total_revisions']} revisions</h1>"
        "<p>PASS requires three independent current GUI projects and readable verified ROM artifacts. "
        "NOT_APPLICABLE is a reviewed source-capability decision, never a runtime PASS. "
        "Private inputs, outputs, patches, screenshots and reports stay local.</p>"
        "<table><tr><th>Game</th><th>Revision</th><th>Check</th><th>Status</th><th>Independent PASS</th><th>Evidence / capability reason</th></tr>"
        + "".join(rows)
        + "</table>"
    )
    (folder / "coverage.html").write_text(page, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=Path(__file__).with_name("workflows") / "coverage.json")
    parser.add_argument("--kit", type=Path, default=run.KIT_ROOT)
    parser.add_argument("--roms", type=Path, required=True)
    parser.add_argument("--reports", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        catalog = json.loads(
            (run.kit_source_root(args.kit) / "retrolarium_kit/core/profiles/repositories.json").read_text(
                encoding="utf-8"
            )
        )
        matrix = load_matrix(args.matrix, catalog)
        if not args.roms.is_dir():
            raise ValueError("--roms must name the owner's local input folder")
        result = audit(args.matrix, matrix, inventory.input_matches(args.roms), read_reports(args.reports))
        write_reports(args.out, result)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"{result['status']}: {result['complete_revisions']}/{result['total_revisions']} revisions")
    print(f"report: {args.out.resolve() / 'coverage.html'}")
    return 0 if result["status"] == "COMPLETE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
