"""Run local real-widget display profiles without changing ROM baselines or host displays."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import html
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time

import display_profiles
import inventory
import run

ROOT = Path(__file__).resolve().parent
DEFAULT_SCENARIOS = (
    "smb1_ju_block.json",
    "smb1_ju_level_settings.json",
    "smb1_ju_world_physics.json",
    "smb1_ju_sprite_pixel.json",
    "smb1_ju_metatile.json",
    "smb1_ju_player_palette.json",
    "smb1_ju_animation_pattern.json",
    "smb1_ju_screen_pattern.json",
    "smb1_ju_text.json",
    "smb1_ju_music_note.json",
)


def attempt_result(case: dict, profile: dict, target: Path, exit_code: int) -> dict:
    paths = list(target.rglob("report.json")) if target.exists() else []
    try:
        report = json.loads(paths[0].read_text(encoding="utf-8")) if len(paths) == 1 else {}
        if not isinstance(report, dict):
            raise ValueError("Child report must be an object")
    except (OSError, ValueError) as error:
        return dict(
            scenario_id=case["id"],
            status="FAIL",
            exit=exit_code,
            report=str(paths[0]) if len(paths) == 1 else None,
            reason=str(error),
            initial_display_failed=False,
        )
    status = report.get("status", "FAIL")
    reason = report.get("stop_reason", "No valid child report")
    if status not in ("PASS", "FAIL", "MISSING_INPUT") or run.STATUS_EXIT.get(status) != exit_code:
        status, reason = "FAIL", "The child report is missing or disagrees with its process exit"
    if status == "PASS":
        try:
            if report.get("scenario_id") != case["id"] or report.get("actual_sha256") != case["expected_sha256"]:
                raise ValueError("Child scenario or ROM baseline differs from the selected case")
            display_profiles.verify_result(report, profile)
            if not inventory.clean_passes(case, [(paths[0], report)]):
                raise ValueError("No complete current-source, geometry and artifact evidence for this case")
            if run.sha256_file(Path(report["rom_path"])) != case["input_sha256"]:
                raise ValueError("Input ROM differs after display acceptance")
        except (OSError, ValueError, TypeError, KeyError) as error:
            status, reason = "FAIL", str(error)
    return dict(
        scenario_id=case["id"],
        status=status,
        exit=exit_code,
        report=str(paths[0]) if len(paths) == 1 else None,
        reason=reason,
        initial_display_failed=report.get("last_step") == "show the real Studio window",
    )


def save_summary(out: Path, data: dict) -> None:
    (out / "display-suite.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    rows = []
    for profile in data["profiles"]:
        for case in profile.get("cases", []):
            report = case.get("report")
            link = (
                f'<a href="{html.escape(Path(report).with_suffix(".html").relative_to(out).as_posix(), quote=True)}">report</a>'
                if report
                else ""
            )
            values = (profile["profile"]["id"], case["scenario_id"], case["status"], case.get("reason", ""))
            rows.append("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in values) + f"<td>{link}</td></tr>")
    page = (
        "<!doctype html><meta charset=utf-8><title>Local display acceptance</title>"
        "<style>body{font:15px system-ui;margin:24px}table{border-collapse:collapse}td,th{border:1px solid #888;padding:7px}</style>"
        f"<h1>{html.escape(data['status'])}: display acceptance</h1>"
        "<p>Local-only ROM runs. Existing output hashes are compared unchanged. Each profile/case is one explicit attempt, with no automatic retries.</p>"
        f"<p>Declared profiles: {len(data['declared_profiles'])}; selected: {len(data['selected_profiles'])}. "
        f"Full matrix PASS: {data.get('full_matrix_pass', False)}. Native multi-monitor transitions are a separate check.</p>"
        "<table><tr><th>Display</th><th>Scenario</th><th>Status</th><th>Reason</th><th>Evidence</th></tr>"
        + "".join(rows)
        + "</table>"
    )
    (out / "display-suite.html").write_text(page, encoding="utf-8")


def stop_owned(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


@contextmanager
def desktop(profile: dict, directory: Path, backend: str):
    if backend == "native":
        yield dict(os.environ)
        return
    if sys.platform != "linux":
        raise RuntimeError("The X11 backend needs the owner's local Linux machine or VM")
    for tool in ("Xvfb", "xauth", "xdpyinfo", "openbox", "xprop"):
        if shutil.which(tool) is None:
            raise RuntimeError(f"Display backend is missing {tool}")
    directory.mkdir(mode=0o700)
    runtime = directory / "runtime"
    runtime.mkdir(mode=0o700)
    number = next(
        (
            n
            for n in range(120, 1000)
            if not Path(f"/tmp/.X11-unix/X{n}").exists() and not Path(f"/tmp/.X{n}-lock").exists()
        ),
        None,
    )
    if number is None:
        raise RuntimeError("No unused local test X display is available")
    auth = directory / "xauthority"
    auth.touch(mode=0o600)
    display = f":{number}"
    subprocess.run(
        ["xauth", "-f", str(auth), "add", display, ".", secrets.token_hex(16)], check=True, capture_output=True
    )
    env = dict(os.environ, DISPLAY=display, XAUTHORITY=str(auth), XDG_RUNTIME_DIR=str(runtime))
    server = manager = None
    with (directory / "xvfb.log").open("w") as log, (directory / "openbox.log").open("w") as wm_log:
        try:
            width, height = profile["framebuffer"]
            server = subprocess.Popen(
                [
                    "Xvfb",
                    display,
                    "-screen",
                    "0",
                    f"{width}x{height}x24",
                    "-dpi",
                    "96",
                    "-nolisten",
                    "tcp",
                    "-auth",
                    str(auth),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 15
            while True:
                if server.poll() is not None:
                    raise RuntimeError("Owned Xvfb exited before becoming ready; see desktop/xvfb.log")
                probe = subprocess.run(
                    ["xdpyinfo", "-display", display], env=env, capture_output=True, text=True, timeout=3
                )
                if probe.returncode == 0:
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("Owned Xvfb did not become ready")
                time.sleep(0.1)
            match = re.search(r"dimensions:\s+(\d+)x(\d+)", probe.stdout)
            if not match or [int(v) for v in match.groups()] != profile["framebuffer"]:
                raise RuntimeError("Actual X11 framebuffer differs from requested profile")
            (directory / "xdpyinfo.txt").write_text(probe.stdout)
            wm_env = dict(env, HOME=str(directory), XDG_CONFIG_HOME=str(directory / "config"))
            manager = subprocess.Popen(["openbox", "--sm-disable"], env=wm_env, stdout=wm_log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 10
            while True:
                if manager.poll() is not None:
                    raise RuntimeError("Owned window manager exited before becoming ready")
                ready = subprocess.run(
                    ["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"], env=env, capture_output=True, text=True, timeout=3
                )
                if "window id" in ready.stdout:
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("Owned window manager did not become ready")
                time.sleep(0.1)
            (directory / "session.json").write_text(
                json.dumps(
                    dict(
                        display=display,
                        framebuffer=profile["framebuffer"],
                        xvfb_pid=server.pid,
                        openbox_pid=manager.pid,
                        local_only=True,
                        tcp_listener=False,
                    ),
                    indent=2,
                )
                + "\n"
            )
            yield env
        finally:
            stop_owned(manager)
            stop_owned(server)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roms", type=Path, required=True)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument("--kit", type=Path, default=run.KIT_ROOT)
    parser.add_argument("--source-archives", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--profile", action="append", default=[])
    parser.add_argument("--scenario", type=Path, action="append", default=[])
    parser.add_argument("--backend", choices=("x11", "native"), default="x11" if sys.platform == "linux" else "native")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI", "").lower() not in ("", "0", "false"):
        parser.error("Private ROM display acceptance is local-only")
    platform = (
        "xcb"
        if args.backend == "x11"
        else "cocoa"
        if sys.platform == "darwin"
        else "windows"
        if os.name == "nt"
        else "xcb"
    )
    declared = display_profiles.default_profiles(platform)
    unknown = set(args.profile) - {p["id"] for p in declared}
    if unknown or args.timeout < 1:
        parser.error(f"Unknown display profiles or invalid timeout: {sorted(unknown)}")
    selected = [p for p in declared if not args.profile or p["id"] in args.profile]
    scenarios = [p.resolve() for p in args.scenario] or [ROOT / name for name in DEFAULT_SCENARIOS]
    cases = [(path, run.load_scenario(path)) for path in scenarios]
    if any(case["expected_sha256"] is None for _, case in cases):
        parser.error("Display acceptance requires previously reviewed output hashes")
    out = run.new_run_directory(args.out, "displays")
    summary = dict(
        status="RUNNING",
        started_at=run.utc_now(),
        backend=args.backend,
        declared_profiles=[p["id"] for p in declared],
        selected_profiles=[p["id"] for p in selected],
        selected_scenarios=[c["id"] for _, c in cases],
        profiles=[],
        automatic_retries=False,
        baselines_modified=False,
        native_monitor_transitions_tested=False,
    )
    save_summary(out, summary)
    for profile in selected:
        directory = out / profile["id"]
        directory.mkdir()
        profile_file = directory / "profile.json"
        profile_file.write_text(json.dumps(profile, indent=2) + "\n")
        row = dict(profile=profile, cases=[], status="RUNNING")
        summary["profiles"].append(row)
        try:
            with desktop(profile, directory / "desktop", args.backend) as env:
                for index, (path, case) in enumerate(cases, 1):
                    target = directory / f"case-{index:02}"
                    command = [
                        sys.executable,
                        "-B",
                        str(ROOT / "run.py"),
                        "--roms",
                        str(args.roms.resolve()),
                        "--scenario",
                        str(path),
                        "--out",
                        str(target),
                        "--studio",
                        str(args.studio.resolve()),
                        "--kit",
                        str(args.kit.resolve()),
                        "--display-profile",
                        str(profile_file),
                        "--timeout",
                        str(args.timeout),
                    ]
                    if args.source_archives:
                        archive = (
                            args.source_archives.resolve()
                            / f"{case['source']['repository']}-{case['source']['commit']}.zip"
                        )
                        command.extend(("--source-archive", str(archive)))
                    with (directory / f"case-{index:02}.log").open("w") as log:
                        result = subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, check=False)
                    item = attempt_result(case, profile, target, result.returncode)
                    status = item["status"]
                    row["cases"].append(item)
                    print(profile["id"], case["id"], status, flush=True)
                    save_summary(out, summary)
                    # An unavailable viewport blocks the remaining editor cases
                    # in this profile. They remain explicitly NOT_RUN, not PASS.
                    if status == "FAIL" and item["initial_display_failed"]:
                        for _, remaining in cases[index:]:
                            row["cases"].append(
                                dict(
                                    scenario_id=remaining["id"],
                                    status="NOT_RUN",
                                    reason="Initial display contract failed",
                                )
                            )
                        break
            row["status"] = "PASS" if all(c["status"] == "PASS" for c in row["cases"]) else "FAIL"
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            row.update(status="ENVIRONMENT_UNAVAILABLE", reason=str(error))
            done = {c["scenario_id"] for c in row["cases"]}
            row["cases"].extend(
                dict(scenario_id=case["id"], status="NOT_RUN", reason=str(error))
                for _, case in cases
                if case["id"] not in done
            )
        save_summary(out, summary)
    summary["status"] = "PASS" if all(r["status"] == "PASS" for r in summary["profiles"]) else "FAIL"
    summary["finished_at"] = run.utc_now()
    summary["full_matrix_pass"] = (
        summary["status"] == "PASS"
        and len(selected) == len(declared)
        and {Path(name).stem for name in DEFAULT_SCENARIOS} <= {case["id"] for _, case in cases}
    )
    save_summary(out, summary)
    print("report:", out / "display-suite.html", flush=True)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
