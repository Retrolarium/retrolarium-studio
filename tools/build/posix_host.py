"""Host-side Linux/macOS LLVM build, Kit staging and frozen input provenance."""

from __future__ import annotations
import argparse
import importlib.util
import json
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_targets import TARGETS

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("windows_host", Path(__file__).with_name("win.py"))
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)


def mac_build_host(public):
    """Describe the command host separately from the container SDK."""
    host = {"system": platform.system(), "architecture": platform.machine()}
    if host["system"] != "Darwin":
        if public:
            raise ValueError("Run the public macOS recipe on the reviewed Mac build host")
        return host

    def query(*args):
        return subprocess.check_output(args, text=True).strip()

    host.update(
        model=query("sysctl", "-n", "hw.model"),
        macos=platform.mac_ver()[0],
        docker_server=query("docker", "info", "--format", "{{.OSType}}/{{.Architecture}}"),
    )
    virtualized = subprocess.run(["sysctl", "-n", "kern.hv_vmm_present"], text=True, capture_output=True)
    if virtualized.returncode == 0 and virtualized.stdout.strip() in {"0", "1"}:
        host["virtualized"] = virtualized.stdout.strip() == "1"
    if shutil.which("xcode-select") and subprocess.run(["xcode-select", "-p"], capture_output=True).returncode == 0:
        host["host_sdk"] = query("xcrun", "--sdk", "macosx", "--show-sdk-version")
        xcode = subprocess.run(["xcodebuild", "-version"], text=True, capture_output=True)
        if xcode.returncode == 0:
            host["xcode"] = xcode.stdout.strip()
    if public:
        from release_matrix import sdk_record, verify_mac_host

        verify_mac_host(sdk_record("macos-amd64").get("build_host"), host)
    return host


def main(target, argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT / "build/release")
    p.add_argument("--work", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--version", default="0.3.0-local")
    p.add_argument("--public-release", action="store_true")
    a = p.parse_args(argv)
    if not 1 <= a.jobs <= 32 or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", a.version):
        p.error("Use jobs 1..32 and a valid package version")
    profile = TARGETS[target]
    work = (a.work or ROOT / "build" / target).resolve()
    delivery = a.out.resolve()
    if work in (ROOT, ROOT.parent) or delivery in (ROOT, ROOT.parent) or work == delivery:
        p.error("Use separate generated scratch and delivery directories")
    work.mkdir(parents=True, exist_ok=True)
    delivery.mkdir(parents=True, exist_ok=True)
    host.check_disk_space(work, 8 * 1024**3)
    sources = {name: host.identity(ROOT.parent / ("retrolarium-" + name)) for name in ("studio", "core", "kit")}
    for dependency in ("core", "kit"):
        if (ROOT / ".github" / (dependency + "-ref")).read_text().strip() != sources[dependency]["commit"]:
            raise ValueError("Use the coordinated " + dependency + " pin")
    image = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", profile["sdk_image"]], text=True
    ).strip()
    if image != profile["sdk_image"]:
        raise ValueError("SDK image identity mismatch")
    from release_matrix import public_build_qualification, sdk_revision

    # These pinned cross SDKs have no recipe revision label. Resolve the
    # mapping only after verifying the immutable image ID above.
    longreach = {"commit": sdk_revision(target, image)}
    build_host = mac_build_host(a.public_release) if target == "macos-amd64" else None
    if a.public_release:
        public_build_qualification(target, image, sources, longreach, build_host)
    lock = json.loads((ROOT / "tools/windows/inputs.lock.json").read_text())
    inputs = {k: lock["downloads"][k] for k in ("mame", "sdl", "ca", "certifi-license")}
    posix_inputs = json.loads(Path(__file__).with_name("inputs.lock.json").read_text())["downloads"]
    selected_inputs = (
        ("python-macos", "bomutils") if target == "macos-amd64" else ("python-linux", "python-linux-notices")
    )
    inputs.update({name: posix_inputs[name] for name in selected_inputs})
    source = json.loads(
        (ROOT.parent / "retrolarium-kit/src/retrolarium_kit/core/toolchains/manifest.json").read_text()
    )["components"]["asl"]["corresponding_sources"][profile["host"]]
    inputs["asl"] = {"file": Path(source["package_path"]).name, "url": source["source_url"], "sha256": source["sha256"]}
    host.fetch_inputs({"downloads": inputs}, work / "inputs")
    builder = image
    if target == "linux-amd64":
        tag = (
            "retrolarium-linux-build-" + host.sha(Path(__file__).with_name("linux.Dockerfile"))[:16] + "-" + image[7:19]
        )
        base_tag = "retrolarium-sdk-" + image[7:19]
        host.run("docker", "tag", image, base_tag)
        context = work / "builder-context"
        context.mkdir(exist_ok=True)
        shutil.copyfile(Path(__file__).with_name("linux.Dockerfile"), context / "Dockerfile")
        shutil.copyfile(work / "inputs/cacert.pem", context / "cacert.pem")
        host.run("docker", "build", "--pull=false", "--build-arg", "SDK_IMAGE=" + base_tag, "-t", tag, context)
        builder = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", tag], text=True).strip()
    stage = work / "kit-stage"
    if stage.exists():
        if not (stage / ".retrolarium-kit-stage").is_file() or not stage.resolve().is_relative_to(work):
            raise ValueError("Unowned Kit staging path")
        shutil.rmtree(stage)
    host.stage_kit_sources(stage, profile["host"])
    (stage / ".retrolarium-kit-stage").write_text("Generated Kit source staging\n")
    provenance = {
        "version": a.version,
        "target": target,
        "minimum_os": profile["minimum_os"],
        "sources": sources,
        "qt_sdk_image": image,
        "longreach": longreach,
        "builder_image": builder,
        "inputs": inputs,
        "source_date_epoch": host.git(ROOT, "show", "-s", "--format=%ct", "HEAD").decode().strip(),
        "recipe_sha256": {
            str(f.relative_to(ROOT)): host.sha(f)
            for f in Path(__file__).parent.rglob("*")
            if f.is_file() and "__pycache__" not in f.parts
        },
        "local_only": not a.public_release,
        "release_qualified": a.public_release,
        "security_tests_local": False,
    }
    if target == "macos-amd64":
        provenance["build_host"] = build_host
    (work / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    # Source trees and compiler flags are immutable within a cache. Packaging
    # changes alone do not require rebuilding large runtime dependencies.
    import hashlib

    dependency_key = {"image": image, "inputs": inputs, "recipes": {}}
    recipes = [ROOT / "tools/windows/toolchains.py"]
    if target == "macos-amd64":
        recipes += [p for p in (ROOT / "tools/mame/macos").iterdir() if p.is_file()]
    else:
        recipes += [Path(__file__).with_name("posix_runtime.py")]
    dependency_key["recipes"] = {p.name: host.sha(p) for p in recipes}
    fingerprint = hashlib.sha256(json.dumps(dependency_key, sort_keys=True).encode()).hexdigest()[:16]
    cache = "retrolarium-" + target + "-" + fingerprint
    host.run("docker", "volume", "create", cache, stdout=subprocess.DEVNULL)
    cmd = ["docker", "run", "--rm", "--label", "retrolarium.build=" + target]
    for source_path, destination, readonly in ((ROOT.parent, "/source", True), (work, "/out", False)):
        cmd += ["--mount", f"type=bind,source={source_path},target={destination}" + (",readonly" if readonly else "")]
    cmd += [
        "--mount",
        f"type=volume,source={cache},target=/build",
        "--env",
        "SOURCE_DATE_EPOCH=" + provenance["source_date_epoch"],
        "--entrypoint",
        "python3",
        builder,
        "/source/retrolarium-studio/tools/build/posix_worker.py",
        "--target",
        target,
        "--jobs",
        str(a.jobs),
    ]
    (work / "build-result.json").write_text('{"status":"RUNNING"}\n')
    print("Building", target, "—", work / "build.log", flush=True)
    try:
        with (work / "build.log").open("w") as log:
            host.run(*cmd, stdout=log, stderr=subprocess.STDOUT)
        for name, identity in sources.items():
            if host.identity(ROOT.parent / ("retrolarium-" + name)) != identity:
                raise ValueError("Source changed during build: " + name)
        receipt = json.loads((work / "success.json").read_text())
        if receipt["status"] != "BUILT" or receipt["target"] != target:
            raise ValueError("Worker did not finish the selected target")
        files = {}
        for name, digest in receipt["files"].items():
            file = work / "delivery" / name
            if Path(name).name != name or host.sha(file) != digest:
                raise ValueError("Invalid or changed delivery artifact")
            shutil.copyfile(file, delivery / name)
            files[name] = digest
        (work / "build-result.json").write_text(json.dumps({"status": "BUILT", "files": files}, indent=2) + "\n")
    except Exception:
        (work / "build-result.json").write_text('{"status":"FAILED"}\n')
        raise
    print("Built", target, "—", delivery, flush=True)
    return 0
