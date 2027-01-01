"""Cross-build compact Windows SDK packages in fresh offline Linux containers."""

import argparse
import json
from pathlib import Path
import re
import subprocess

from win import ROOT, git, sha, identity


def run(*args, **kwargs):
    return subprocess.run(["docker", *map(str, args)], check=True, **kwargs)


def snapshots():
    commits = {"studio": git(ROOT, "rev-parse", "HEAD").decode().strip()}
    for name in ("core", "kit"):
        commits[name] = git(ROOT, "show", commits["studio"] + ":.github/" + name + "-ref").decode().strip()
        if not re.fullmatch("[0-9a-f]{40}", commits[name]):
            raise ValueError(f"Unpinned {name} dependency")
    return commits


def stages(requested):
    selected = set(requested)
    if "package" in selected:
        selected.update(("native", "kit", "mame", "python-runtime", "nsis"))
    if "mame" in selected:
        selected.update(("prerequisites", "yy"))
    if "kit" in selected:
        selected.add("assemblers")
    if "python-runtime" in selected:
        selected.update(("python-extensions", "yy"))
    if "python-extensions" in selected:
        selected.update(("python-link", "dependencies"))
    if "python-link" in selected:
        selected.add("python-objects")
    if "python-objects" in selected:
        selected.add("prerequisites")
    return [
        s
        for s in (
            "native",
            "assemblers",
            "dependencies",
            "prerequisites",
            "python-objects",
            "python-link",
            "python-extensions",
            "yy",
            "python-runtime",
            "nsis",
            "kit",
            "mame",
            "package",
        )
        if s in selected
    ]


def export_package(container, destination, artifacts):
    delivery = destination / "delivery"
    driver = destination / "testing"
    destination.mkdir(parents=True)
    delivery.mkdir()
    driver.mkdir()
    for name, digest in artifacts["files"].items():
        if Path(name).name != name:
            raise ValueError("Invalid delivery name")
        run("cp", container + ":/out/delivery/" + name, delivery / name)
        if sha(delivery / name) != digest:
            raise ValueError("Delivery hash mismatch: " + name)
    gui = artifacts["gui_driver"]
    target = driver / "retrolarium-gui-regression.exe"
    run("cp", container + ":/out/" + gui["path"], target)
    if sha(target) != gui["sha256"]:
        raise ValueError("GUI driver hash mismatch")


def export_maps(container, work):
    """Retain the link evidence before the offline worker is removed."""
    maps = {}
    for name in (
        "native/retrolarium-studio.map",
        "native/retrolarium-setup.map",
        "mame.map",
        "yy/retrolarium_yy.map",
        "python-link/python314.map",
    ):
        target = work / "maps" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        run("cp", container + ":/out/" + name, target)
        maps[name] = sha(target)
    return maps


def coordinated(args, arch, delivery):
    """Use the same committed snapshots and offline stages as individual builds."""
    from build_targets import TARGETS, windows_target, CRT_SOURCE
    from release_matrix import check_sdk_image, public_build_qualification, sdk_revision, verify_windows_sdk
    import shutil
    import tempfile

    target = windows_target(arch)
    profile = TARGETS[target]
    image = profile["sdk_image"]
    crt = profile["longreach_crt"]
    commits = snapshots()
    qt = identity(args.qt_kit)
    longreach = {"commit": sdk_revision(target, image)}
    if qt["commit"] != longreach["commit"] or qt["status"]:
        raise ValueError("Check out the clean Longreach Qt revision recorded for " + target)
    record = json.loads(git(args.qt_kit, "show", longreach["commit"] + ":" + CRT_SOURCE))
    if record.get("revision") != crt["revision"] or not record.get("repository"):
        raise ValueError("The Qt recipe selects a different Longreach CRT source")
    check_sdk_image(image, longreach["commit"], crt["revision"])
    verify_windows_sdk(target, image, crt)
    sources = {name: identity(ROOT.parent / ("retrolarium-" + name)) for name in commits}
    if any(sources[name]["commit"] != value or sources[name]["status"] for name, value in commits.items()):
        raise ValueError("Use clean Studio, Core and Kit checkouts at the coordinated revisions")
    if args.public_release:
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[0-9]+)?", args.version):
            raise ValueError("Public Windows builds require an explicit release version")
        public_build_qualification(target, image, sources, longreach, crt=crt)

    # Each invocation exports to a new scratch directory. Only the two release
    # artifacts enter the common output, never the driver or per-arch receipts.
    work = Path(tempfile.mkdtemp(prefix=target + "-", dir=args.out))
    request = argparse.Namespace(
        arch=arch,
        image=image,
        crt_revision=crt["revision"],
        inputs=args.longreach_inputs,
        stage=stages(["package"]),
        version=args.version,
        jobs=args.jobs,
        delivery=work / "package",
        out=work / "receipt.json",
    )
    build(request, commits, coordinated_build=True, public=args.public_release)
    if identity(args.qt_kit) != qt or any(
        identity(ROOT.parent / ("retrolarium-" + name)) != old for name, old in sources.items()
    ):
        raise ValueError("Sources changed during coordinated Windows build")
    result = json.loads(request.out.read_text(encoding="utf-8"))["stages"]["package"]
    artifacts = result["artifacts"]
    verify_windows_sdk(target, image, result["sdk"])
    if result["sdk"].get("repository") != record["repository"]:
        raise ValueError("The CRT source repository differs from the Qt recipe")
    if artifacts["release_qualified"] is not args.public_release:
        raise ValueError("Unexpected Windows SDK or qualification in worker receipt")
    stem = f"RetrolariumStudio-{args.version}-{target}"
    names = [stem + ".zip", stem + "-setup.exe"]
    if set(artifacts["files"]) != set(names + ["SHA256SUMS.txt"]):
        raise ValueError("Unexpected Windows delivery inventory")
    with tempfile.TemporaryDirectory(dir=delivery) as staging:
        for name in names:
            temp = Path(staging) / name
            shutil.copyfile(request.delivery / "delivery" / name, temp)
            if sha(temp) != artifacts["files"][name]:
                raise ValueError("Windows delivery changed during export")
        for name in names:
            (Path(staging) / name).replace(delivery / name)
    print("Windows build receipt:", request.out)
    return 0


def build(args, commits, *, coordinated_build=False, public=False):
    lock = json.loads(git(ROOT, "show", commits["studio"] + ":tools/windows/inputs.lock.json"))
    items = []
    if "package" in args.stage:
        items.append(lock["downloads"]["certifi-license"])
    if "mame" in args.stage:
        items.append(lock["downloads"]["mame"])
    if "nsis" in args.stage:
        items.extend(lock["downloads"][key] for key in ("nsis", "scons", "zlib", "7zip"))
    if "python-runtime" in args.stage:
        items.append(lock["downloads"]["ca"])
    if "dependencies" in args.stage:
        for name in ("ffi", "sqlite", "openssl"):
            items.append(lock["downloads"][name])
    if "prerequisites" in args.stage or "python-objects" in args.stage:
        for name in ("sdl", "python", "zlib"):
            items.append(lock["downloads"][name])
    if {"python-link", "yy"}.intersection(args.stage):
        extra = json.loads(git(ROOT, "show", commits["studio"] + ":tools/windows/longreach-inputs.json"))
        items.append(extra["mingw5"])
        if "yy" in args.stage:
            items.append(lock["downloads"]["yy"])
        if {"python-extensions", "yy"}.intersection(args.stage):
            items.append(extra["mingw13"])
        if "python-extensions" in args.stage:
            items.extend(lock["downloads"][name] for name in ("bzip2", "xz", "mpdecimal", "zstd"))
    if "assemblers" in args.stage:
        archives = json.loads(git(ROOT, "show", commits["studio"] + ":tools/windows/assembler-archives.json"))
        for record in archives.values():
            items.append({"file": record["commit"] + ".tar", "sha256": record["sha256"]})
        manifest = json.loads(
            git(
                ROOT.parent / "retrolarium-kit",
                "show",
                commits["kit"] + ":src/retrolarium_kit/core/toolchains/manifest.json",
            )
        )
        source = manifest["components"]["asl"]["corresponding_sources"]["windows-x86_64"]
        items.append({"file": Path(source["package_path"]).name, "sha256": source["sha256"]})
    downloads = {}
    for item in items:
        file = args.inputs / item["file"]
        if sha(file) != item["sha256"]:
            raise ValueError(f"Unexpected input for {file.name}")
        downloads[file] = item["sha256"]
    epoch = git(ROOT, "show", "-s", "--format=%ct", commits["studio"]).decode().strip()
    container = (
        run(
            "run",
            "--pull=never",
            "--network=none",
            "--detach",
            "--rm",
            "--env",
            "SOURCE_DATE_EPOCH=" + epoch,
            "--entrypoint",
            "sleep",
            args.image,
            "infinity",
            stdout=subprocess.PIPE,
        )
        .stdout.decode()
        .strip()
    )
    try:
        run("exec", container, "mkdir", "-p", "/source", "/inputs", "/build", "/out")
        for name, commit in commits.items():
            repo = "retrolarium-" + name
            source = ROOT if name == "studio" else ROOT.parent / repo
            snapshot = git(source, "archive", "--format=tar", "--prefix=" + repo + "/", commit)
            run("exec", "-i", container, "tar", "-xf", "-", "-C", "/source", input=snapshot)
        for file in downloads:
            run("cp", file, container + ":/inputs/" + file.name)
        receipt = {
            "commits": commits,
            "image": args.image,
            "version": args.version,
            "inputs": {f.name: digest for f, digest in downloads.items()},
            "stages": {},
        }
        for stage in args.stage:
            run(
                "exec",
                "-w",
                "/source/retrolarium-studio/tools/windows",
                container,
                "python3",
                "-B",
                "longreach.py",
                "--arch",
                args.arch,
                "--jobs",
                args.jobs,
                "--version",
                args.version,
                "--commits",
                json.dumps(commits),
                "--builder-image",
                args.image,
                "--crt-revision",
                args.crt_revision,
                *(["--coordinated"] if coordinated_build else []),
                *(["--public-release"] if public else []),
                stage,
            )
            result = run("exec", container, "cat", "/out/" + stage + ".json", stdout=subprocess.PIPE)
            receipt["stages"][stage] = json.loads(result.stdout)
        if coordinated_build:
            receipt["link_maps"] = export_maps(container, args.out.parent)
        if args.delivery:
            export_package(container, args.delivery, receipt["stages"]["package"]["artifacts"])
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(receipt, output, indent=2)
            output.write("\n")
    finally:
        run("stop", "--timeout=2", container, stdout=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=("x86", "x64"), required=True)
    parser.add_argument("--image", required=True, help="Local Docker image ID, including sha256:")
    parser.add_argument("--crt-revision", required=True, help="Exact Longreach CRT commit")
    parser.add_argument("--inputs", type=Path, help="Existing local source archive directory")
    parser.add_argument("--delivery", type=Path, help="New directory for local package and separate GUI driver")
    parser.add_argument("--out", type=Path, required=True, help="New local JSON receipt")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--version", default="0.3.0-local")
    parser.add_argument(
        "stage",
        nargs="+",
        choices=(
            "native",
            "dependencies",
            "assemblers",
            "prerequisites",
            "python-objects",
            "python-link",
            "python-extensions",
            "yy",
            "python-runtime",
            "nsis",
            "kit",
            "mame",
            "package",
        ),
    )
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image) or not re.fullmatch("[0-9a-f]{40}", args.crt_revision):
        parser.error("Use a full image ID and CRT commit")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", args.version):
        parser.error("Invalid build version")
    if args.jobs not in range(1, 33) or len(set(args.stage)) != len(args.stage):
        parser.error("Choose 1..32 jobs and list each stage once")
    if set(args.stage) - {"native"} and not args.inputs:
        parser.error("Only native can run without --inputs")
    if args.delivery and (
        "package" not in args.stage or args.delivery.exists() or args.delivery.resolve() == args.out.resolve()
    ):
        parser.error("--delivery requires package and a new directory distinct from --out")
    if args.out.exists():
        parser.error("Choose a new receipt path")
    args.stage = stages(args.stage)
    build(args, snapshots())


if __name__ == "__main__":
    main()
