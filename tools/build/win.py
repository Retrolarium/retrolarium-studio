"""Build local Windows x86 and x64 packages in Linux Longreach LLVM containers.

No Windows compiler or Windows executable is used by this build command.
Native/GUI runtime acceptance is separate; security suites belong on GitHub.
"""

from __future__ import annotations
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_targets import windows_target

ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / "tools/windows"


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(*args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.check_output(["git", "-C", str(root), *args], env=env)


def identity(root):
    tracked = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")
    files = {name: sha(root / name) for name in sorted(set(filter(None, tracked))) if (root / name).is_file()}
    return {
        "commit": git(root, "rev-parse", "HEAD").decode().strip(),
        "working_tree_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
        "status": git(root, "status", "--porcelain=v1").decode(),
        "tracked_files": list(filter(None, git(root, "ls-files", "-z").decode().split("\0"))),
        "files": files,
    }


def stage_kit_sources(destination, host):
    sys.path.insert(0, str(ROOT.parent / "retrolarium-kit/tools"))
    from package_kit import stage

    saved = {k: v for k, v in os.environ.items() if k.startswith("GIT_")}
    try:
        for key in saved:
            del os.environ[key]
        stage(destination, host, include_payloads=False)
    finally:
        os.environ.update(saved)


def check_disk_space(output, minimum=16 * 1024**3):
    """Check output storage and the Windows Docker Desktop data drive."""
    import shutil

    paths = {Path(output)}
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            settings = Path(appdata) / "Docker/settings-store.json"
            if settings.is_file():
                values = json.loads(settings.read_text())
                for key in ["CustomWslDistroDir", "DiskImageLocation"]:
                    if values.get(key) and Path(values[key]).exists():
                        paths.add(Path(values[key]))
    for path in paths:
        if shutil.disk_usage(path).free < minimum:
            raise ValueError(f"Insufficient build storage at {path}: keep at least {minimum // 1024**3} GiB free")


def fetch_inputs(lock, destination):
    destination.mkdir(parents=True, exist_ok=True)
    for name, entry in lock["downloads"].items():
        target = destination / entry["file"]
        if target.exists():
            if sha(target) != entry["sha256"]:
                raise ValueError("Cached input hash mismatch: " + target.name)
            continue
        print("Downloading", name, flush=True)
        partial = target.with_suffix(target.suffix + ".part")
        try:
            with urllib.request.urlopen(entry["url"], timeout=120) as response, partial.open("wb") as stream:
                while chunk := response.read(1024 * 1024):
                    stream.write(chunk)
            if sha(partial) != entry["sha256"]:
                raise ValueError("Downloaded input hash mismatch: " + target.name)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)


def fetch_asl_source(destination):
    component = json.loads(
        (ROOT.parent / "retrolarium-kit/src/retrolarium_kit/core/toolchains/manifest.json").read_text()
    )["components"]["asl"]
    source = component["corresponding_sources"]["windows-x86_64"]
    fetch_inputs(
        {
            "downloads": {
                "asl": {
                    "file": Path(source["package_path"]).name,
                    "url": source["source_url"],
                    "sha256": source["sha256"],
                }
            }
        },
        destination,
    )


def cache_name(arch, args, lock, images):
    patches = {p.name: sha(p) for p in sorted((RECIPE / "patches").glob("*.patch"))}
    fingerprint = hashlib.sha256(json.dumps([lock, images[arch], patches], sort_keys=True).encode()).hexdigest()[:12]
    return args.cache_prefix + "-" + arch + "-" + fingerprint


def cache_ready(arch, args, lock, images):
    volume = cache_name(arch, args, lock, images)
    exists = subprocess.run(
        ["docker", "volume", "inspect", volume], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    if exists.returncode:
        return False
    check = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--mount",
            f"type=volume,source={volume},target=/cache,readonly",
            "--entrypoint",
            "/bin/sh",
            images[arch],
            "-c",
            "test -f /cache/mame/consoles.exe && test -f /cache/python-out/_ssl.pyd && test -f /cache/nsis-install/bin/makensis",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return check.returncode == 0


def command(arch, args, lock, images, provenance_path):
    output = args.out / arch
    output.mkdir(parents=True, exist_ok=True)
    volume = cache_name(arch, args, lock, images)
    # The selected cache is architecture + lock/image specific. It never names an
    # installed application and contains no host source checkout.
    run("docker", "volume", "create", volume, stdout=subprocess.DEVNULL)
    cmd = [
        "docker",
        "run",
        "--rm",
        "--label",
        "retrolarium.windows-llvm=" + arch,
        "--mount",
        f"type=volume,source={volume},target=/build",
        "--mount",
        f"type=bind,source={ROOT.parent},target=/source,readonly",
        "--mount",
        f"type=bind,source={RECIPE},target=/recipe,readonly",
        "--mount",
        f"type=bind,source={args.qt_kit},target=/longreach,readonly",
        "--mount",
        f"type=bind,source={args.out / 'inputs'},target=/inputs,readonly",
        "--mount",
        f"type=bind,source={output},target=/out",
        "--mount",
        f"type=bind,source={provenance_path},target=/provenance.json,readonly",
        "--mount",
        f"type=bind,source={args.out / ('kit-stage-' + arch)},target=/kit-stage,readonly",
        "--env",
        "SOURCE_DATE_EPOCH=" + args.epoch,
        "--entrypoint",
        "python3",
        images[arch],
        "/recipe/build.py",
        "--arch",
        arch,
        "--jobs",
        str(args.jobs),
        "--version",
        args.version,
        "--provenance",
        "/provenance.json",
    ]
    if args.styled_installer:
        cmd.append("--styled-installer")
    return cmd


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--qt-kit", required=True, type=Path, help="Longreach Qt checkout; LLVM images must be built locally"
    )
    p.add_argument("--arch", choices=["i386", "amd64"], required=True)
    p.add_argument("--out", type=Path, default=ROOT / "build/release")
    p.add_argument("--work", type=Path, help="Generated scratch directory, separate from delivery")
    p.add_argument("--jobs", type=int, default=4, help="Compiler processes per architecture")
    p.add_argument("--version", default="0.3.0-local")
    p.add_argument("--styled-installer", action="store_true", help="Use the Qt setup UI with a CRT-free bootstrap")
    p.add_argument("--public-release", action="store_true", help="Require clean sources and completed SDK reviews")
    p.add_argument(
        "--cache-prefix", default="retrolarium-windows-llvm", help="Name prefix for lock/image keyed Docker caches"
    )
    a = p.parse_args(argv)
    if a.jobs < 1 or a.jobs > 32:
        p.error("--jobs must be 1..32")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", a.version):
        p.error("Invalid package version")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,60}", a.cache_prefix):
        p.error("Invalid cache prefix")
    delivery = a.out.resolve()
    delivery.mkdir(parents=True, exist_ok=True)
    a.out = (a.work or ROOT / "build" / ("win-" + a.arch)).resolve()
    selected = ["x86" if a.arch == "i386" else "x64"]
    a.styled_installer = True
    a.qt_kit = a.qt_kit.resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.out == ROOT or a.out == ROOT.parent:
        p.error("Output must be a dedicated generated directory")
    check_disk_space(a.out, minimum=4 * 1024**3)
    lock = json.loads((RECIPE / "inputs.lock.json").read_text())
    images = {}
    for arch in selected:
        profile = lock["architectures"][arch]
        image = profile["sdk_image"]
        actual = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", image], text=True
        ).strip()
        if actual != image:
            raise ValueError("SDK image identity mismatch: " + arch)
        toolchain = a.qt_kit / "cmake/qt5" / ("toolchain-win-" + profile["sdk_profile"] + "-llvm.cmake")
        if not toolchain.is_file():
            raise ValueError("Missing LLVM toolchain " + str(toolchain))
        images[arch] = actual
    warm = all(cache_ready(arch, a, lock, images) for arch in selected)
    check_disk_space(a.out, minimum=(4 if warm else 16) * 1024**3)
    sources = {name: identity(ROOT.parent / ("retrolarium-" + name)) for name in ["studio", "core", "kit"]}
    for dependency in ["core", "kit"]:
        pin = (ROOT / ".github" / (dependency + "-ref")).read_text().strip()
        if pin != sources[dependency]["commit"]:
            raise ValueError(dependency + " differs from the coordinated source pin")
    longreach = identity(a.qt_kit)
    if a.public_release:
        from release_matrix import public_build_qualification

        if not a.styled_installer or not re.fullmatch(r"\d+\.\d+\.\d+(?:-rc\.\d+)?", a.version):
            raise ValueError("public LLVM builds require the styled installer and an explicit release version")
        for arch, image in images.items():
            public_build_qualification(windows_target(arch), image, sources, longreach)
    a.epoch = git(ROOT, "show", "-s", "--format=%ct", "HEAD").decode().strip()
    provenance = {
        "version": a.version,
        "images": images,
        "sources": sources,
        "longreach": longreach,
        "source_date_epoch": a.epoch,
        "recipe_sha256": {
            p.relative_to(RECIPE).as_posix(): sha(p)
            for p in sorted(RECIPE.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts
        },
        "local_only": not a.public_release,
        "release_qualified": a.public_release,
        "security_tests_local": False,
    }
    path = a.out / "provenance.json"
    path.write_text(json.dumps(provenance, indent=2) + "\n")
    result_path = a.out / "build-result.json"
    result_path.write_text(json.dumps({"status": "RUNNING", "local_only": not a.public_release}) + "\n")
    fetch_inputs(lock, a.out / "inputs")
    fetch_asl_source(a.out / "inputs")

    # Resolve Git worktree metadata on the host. Windows worktree .git paths
    # cannot be resolved inside Linux containers; package_kit runs only pure
    # source/payload staging, never a Windows program or compiler.
    for arch in selected:
        profile = lock["architectures"][arch]
        destination = a.out / ("kit-stage-" + arch)
        if destination.exists():
            import shutil

            marker = destination / ".retrolarium-kit-stage"
            if not marker.is_file():
                raise ValueError("Unmarked Kit staging directory: " + str(destination))
            if not destination.resolve().is_relative_to(a.out) or destination.resolve() == a.out:
                raise ValueError("Kit staging escaped its scratch directory")
            shutil.rmtree(destination)
        stage_kit_sources(destination, profile["kit_host"])
        (destination / ".retrolarium-kit-stage").write_text("Generated Kit staging\n")

    def build(arch):
        log = a.out / arch / "build.log"
        log.parent.mkdir(exist_ok=True)
        print("Building Windows", arch, "—", log, flush=True)
        with log.open("w") as stream:
            run(*command(arch, a, lock, images, path), stdout=stream, stderr=subprocess.STDOUT)
        print("Built Windows", arch, flush=True)

    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(build, arch): arch for arch in selected}
        for future in concurrent.futures.as_completed(futures):
            try:
                future.result()
            except Exception as error:
                failures.append((futures[future], str(error)))
                print("BUILD FAILED", futures[future], str(error), file=sys.stderr)
    if failures:
        result_path.write_text(json.dumps({"status": "FAILED", "failures": failures}, indent=2) + "\n")
        return 1
    # Ensure no checkout changed during the build before reporting success.
    for name, record in sources.items():
        if identity(ROOT.parent / ("retrolarium-" + name)) != record:
            raise ValueError("Source changed during build: " + name)
    if identity(a.qt_kit) != provenance["longreach"]:
        raise ValueError("Longreach toolchain checkout changed during build")
    deliverables = {}
    for arch in selected:
        receipt = json.loads((a.out / arch / "success.json").read_text())
        if receipt.get("status") != "BUILT" or receipt.get("architecture") != arch:
            raise ValueError("Missing architecture completion receipt: " + arch)
        for relative in receipt["files"] + ["delivery/SHA256SUMS.txt"]:
            file = a.out / arch / relative
            if not file.resolve().is_relative_to((a.out / arch / "delivery").resolve()):
                raise ValueError("Artifact is outside its delivery directory")
            import shutil

            target_name = file.name.replace("windows-" + arch, windows_target(arch))
            if file.suffix == ".txt":
                continue
            shutil.copyfile(file, delivery / target_name)
            deliverables[target_name] = sha(delivery / target_name)
    (a.out / "build-result.json").write_text(
        json.dumps({"status": "BUILT", "local_only": not a.public_release, "files": deliverables}, indent=2) + "\n"
    )
    print("Built Windows package:", delivery, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
