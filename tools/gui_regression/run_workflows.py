"""Run explicit workflow checks on a local desktop, retaining every independent attempt."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import run
import workflow_matrix


def select_cases(matrix_path: Path, matrix: dict, identifiers: list[str], checks: list[str], games: list[str]) -> list:
    available = []
    for row in matrix["revisions"]:
        for check, entry in row["checks"].items():
            if entry.get("scenario"):
                path = matrix_path.parent / entry["scenario"]
                available.append((check, path, run.load_scenario(path)))
    if set(identifiers) - {case["id"] for _, _, case in available}:
        raise ValueError("Unknown workflow scenario ID")
    if set(checks) - set(workflow_matrix.CHECKS):
        raise ValueError("Unknown workflow check")
    if set(games) - {row["game"] for row in matrix["revisions"]}:
        raise ValueError("Unknown catalog game")
    selected = [
        (check, path, case)
        for check, path, case in available
        if (not identifiers or case["id"] in identifiers)
        and (not checks or check in checks)
        and (not games or case["game"] in games)
    ]
    if not selected:
        raise ValueError("No implemented scenarios match the requested selection")
    return selected


def child_command(args, path: Path, case: dict, output: Path) -> list[str]:
    command = [
        sys.executable,
        "-B",
        str(Path(__file__).with_name("run.py")),
        "--scenario",
        str(path.resolve()),
        "--roms",
        str(args.roms.resolve()),
        "--out",
        str(output.resolve()),
        "--studio",
        str(args.studio.resolve()),
        "--kit",
        str(args.kit.resolve()),
        "--timeout",
        str(args.timeout),
    ]
    if args.source_archives:
        source = case["source"]
        archive = args.source_archives / (source["repository"] + "-" + source["commit"] + ".zip")
        if not archive.is_file():
            raise ValueError("Missing explicit pinned source archive: " + str(archive))
        command.extend(["--source-archive", str(archive.resolve())])
    return command


def attempt_result(case: dict, repeat: int, folder: Path, exit_code: int) -> dict:
    paths = list(folder.glob("*/report.json"))
    report = json.loads(paths[0].read_text(encoding="utf-8")) if len(paths) == 1 else {}
    status = report.get("status", "FAIL")
    reason = report.get("stop_reason", "")
    if status not in ("PASS", "FAIL", "MISSING_INPUT", "BASELINE_PENDING") or run.STATUS_EXIT.get(status) != exit_code:
        status, reason = "FAIL", "The child report is missing or disagrees with its process exit"
    expected_status = "BASELINE_PENDING" if case["expected_sha256"] is None else "PASS"
    if status in ("PASS", "BASELINE_PENDING") and status != expected_status:
        status, reason = "FAIL", "The child status differs from the explicit baseline state"
    if status in ("PASS", "BASELINE_PENDING"):
        actual = report.get("actual_sha256")
        if (
            report.get("scenario_id") != case["id"]
            or not isinstance(actual, str)
            or not run.SHA256.fullmatch(actual)
            or report.get("workflow_verified") is not True
            or (case["expected_sha256"] is not None and actual != case["expected_sha256"])
        ):
            status, reason = "FAIL", "The child lacks verified evidence for this exact scenario and baseline"
    return dict(
        scenario_id=case["id"],
        repeat=repeat,
        status=status,
        exit_code=exit_code,
        actual_sha256=report.get("actual_sha256"),
        reason=reason,
        report=str(paths[0].resolve()) if len(paths) == 1 else None,
    )


def write_summary(output: Path, summary: dict) -> None:
    (output / "workflow-suite.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=Path(__file__).with_name("workflows") / "coverage.json")
    parser.add_argument("--roms", type=Path, required=True)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument("--kit", type=Path, default=run.KIT_ROOT)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--source-archives", type=Path, help="Local repository-commit.zip files; Kit verifies their contents"
    )
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--check", action="append", default=[])
    parser.add_argument("--game", action="append", default=[])
    parser.add_argument("--repeat", type=int, default=3, help="Independent clean projects, never retries (default 3)")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI", "").lower() not in ("", "0", "false"):
        parser.error("Private ROM workflow runs are local-only; CI may run ROM-free infrastructure tests")
    if args.repeat < 1 or args.timeout < 1:
        parser.error("--repeat and --timeout must be positive")
    try:
        catalog = json.loads(
            (run.kit_source_root(args.kit) / "retrolarium_kit/core/profiles/repositories.json").read_text(
                encoding="utf-8"
            )
        )
        matrix = workflow_matrix.load_matrix(args.matrix, catalog)
        cases = select_cases(args.matrix, matrix, args.case, args.check, args.game)
        for _, path, case in cases:
            child_command(args, path, case, args.out)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    output = run.new_run_directory(args.out, "workflows")
    summary = dict(
        status="RUNNING",
        started_at=run.utc_now(),
        automatic_retries=False,
        declared_revisions=len(matrix["revisions"]),
        declared_checks=list(workflow_matrix.CHECKS),
        selected_scenarios=[case["id"] for _, _, case in cases],
        planned_runs=len(cases) * args.repeat,
        runs=[],
        complete=False,
        full_coverage=False,
    )
    write_summary(output, summary)
    for index, (check, path, case) in enumerate(cases, 1):
        for repeat in range(1, args.repeat + 1):
            folder = output / f"c{index:03}-r{repeat:02}"
            folder.mkdir()
            try:
                with (folder / "runner.log").open("w", encoding="utf-8") as log:
                    process = subprocess.run(
                        child_command(args, path, case, folder), stdout=log, stderr=subprocess.STDOUT, check=False
                    )
                item = attempt_result(case, repeat, folder, process.returncode)
            except (OSError, ValueError) as error:
                item = dict(scenario_id=case["id"], repeat=repeat, status="FAIL", reason=str(error), report=None)
            item["check"] = check
            summary["runs"].append(item)
            summary["complete"] = len(summary["runs"]) == summary["planned_runs"]
            write_summary(output, summary)
            print(f"{case['id']} [{repeat}/{args.repeat}]: {item['status']}", flush=True)
            hashes = {
                row.get("actual_sha256")
                for row in summary["runs"]
                if row["scenario_id"] == case["id"] and row["status"] in ("PASS", "BASELINE_PENDING")
            }
            if len(hashes) > 1 or None in hashes:
                summary.update(status="FAIL", stop_reason="Independent runs produced different output hashes")
            elif item["status"] in ("FAIL", "MISSING_INPUT"):
                summary["status"] = item["status"]
            if summary["status"] != "RUNNING":
                break
        if summary["status"] != "RUNNING":
            break
    if summary["status"] == "RUNNING":
        summary["status"] = (
            "BASELINE_PENDING" if any(row["status"] == "BASELINE_PENDING" for row in summary["runs"]) else "PASS"
        )
    # Re-read all evidence and artifacts. A selected successful batch is not full matrix coverage.
    coverage = workflow_matrix.audit(
        args.matrix, matrix, workflow_matrix.inventory.input_matches(args.roms), workflow_matrix.read_reports([output])
    )
    workflow_matrix.write_reports(output, coverage)
    summary.update(
        finished_at=run.utc_now(), full_coverage=coverage["status"] == "COMPLETE", matrix_status=coverage["status"]
    )
    write_summary(output, summary)
    print(f"report: {output / 'coverage.html'}", flush=True)
    return run.STATUS_EXIT[summary["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
