"""Inspect four-platform packages as data and prepare a qualified release set.

No package is installed or executed. Preparing an inventory is permitted for a
private RC; publication notes additionally require checked-in SDK reviews.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import struct
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

import release
from macho_requirements import Deployment

from build_targets import TARGETS as BUILD_TARGETS, longreach_notices

TARGETS = {name: (profile["host"], profile["suffix"]) for name, profile in BUILD_TARGETS.items()}
MAX_FILE = 512 * 1024**2
MAX_TOTAL = 8 * 1024**3
MAX_ENTRIES = 100_000


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def member_name(name: str) -> str:
    while name.startswith("./"):
        name = name[2:]
    if name in ("", "."):
        return ""
    if "\\" in name or ":" in name or name.startswith("/") or ".." in name.split("/"):
        raise ValueError(f"invalid package member: {name}")
    return PurePosixPath(name).as_posix()


def read_exact(stream, size: int) -> bytes:
    if not 0 <= size <= MAX_FILE:
        raise ValueError("package member exceeds the supported size")
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("truncated package member")
    return data


def deb_payload(path: Path) -> bytes:
    payloads = []
    with path.open("rb") as stream:
        if stream.read(8) != b"!<arch>\n":
            raise ValueError("not a Debian ar package")
        version = None
        while header := stream.read(60):
            if len(header) != 60 or header[58:] != b"`\n":
                raise ValueError("invalid Debian member header")
            name = header[:16].decode("ascii").strip().removesuffix("/")
            size = int(header[48:58])
            data = read_exact(stream, size)
            if size % 2:
                read_exact(stream, 1)
            if name == "debian-binary":
                version = data
            elif name.startswith("data.tar"):
                payloads.append(data)
    if version != b"2.0\n" or len(payloads) != 1:
        raise ValueError("Debian package must contain version 2.0 and one data archive")
    return payloads[0]


def pkg_payload(path: Path) -> bytes:
    with path.open("rb") as stream:
        magic, header_size, version, compressed, plain, _ = struct.unpack(">4sHHQQI", read_exact(stream, 28))
        if magic != b"xar!" or header_size != 28 or version != 1 or plain > 8 * 1024**2:
            raise ValueError("unsupported macOS flat package header")
        decoder = zlib.decompressobj()
        xml = decoder.decompress(read_exact(stream, compressed), plain + 1)
        if len(xml) != plain or not decoder.eof or decoder.unused_data or b"<!DOCTYPE" in xml:
            raise ValueError("invalid macOS package table")
        toc = ET.fromstring(xml)
        entries = [item.find("data") for item in toc.findall("./toc/file") if item.findtext("name") == "Payload"]
        if len(entries) != 1 or entries[0] is None:
            raise ValueError("expected one component package Payload")
        record = entries[0]
        offset, length = int(record.findtext("offset")), int(record.findtext("length"))
        if offset < 0 or header_size + compressed + offset + length > path.stat().st_size:
            raise ValueError("macOS Payload lies outside the package")
        stream.seek(header_size + compressed + offset)
        data = read_exact(stream, length)
        checksum = record.find("archived-checksum")
        if checksum is None or checksum.get("style") not in ("sha1", "sha256"):
            raise ValueError("macOS Payload has no supported container checksum")
        if hashlib.new(checksum.get("style"), data).hexdigest() != checksum.text:
            raise ValueError("macOS Payload container checksum differs")
        if not data.startswith(b"\x1f\x8b"):
            raise ValueError("expected a gzip cpio component Payload")
        return data


def cpio_members(data: bytes):
    # pkgbuild emits portable ASCII (odc) cpio; do not extract it to disk.
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        links = {}
        total = 0
        for _ in range(MAX_ENTRIES):
            header = read_exact(stream, 76)
            if header[:6] != b"070707":
                raise ValueError("unsupported component cpio header (expected odc)")
            mode = int(header[18:24], 8)
            namesize, size = int(header[59:65], 8), int(header[65:76], 8)
            if not 1 <= namesize <= 4096:
                raise ValueError("invalid cpio member name length")
            raw_name = read_exact(stream, namesize)
            if not raw_name.endswith(b"\0") or b"\0" in raw_name[:-1]:
                raise ValueError("invalid cpio member name")
            name = raw_name[:-1].decode("utf-8")
            if name == "TRAILER!!!":
                if size or stream.read(4096).strip(b"\0") or stream.read(1):
                    raise ValueError("unexpected data after the cpio trailer")
                return
            total += size
            if total > MAX_TOTAL:
                raise ValueError("component Payload exceeds the supported size")
            body = read_exact(stream, size)
            if stat.S_ISREG(mode) and int(header[36:42], 8) > 1:
                identity = header[6:18]
                if size:
                    links[identity] = body
                elif identity in links:
                    body = links[identity]
                else:
                    # Ambiguous forward hardlinks must not silently become empty files.
                    raise ValueError("unsupported forward cpio hardlink")
            yield name, mode, body
    raise ValueError("component Payload has no cpio trailer")


def members(path: Path, target: str):
    if target.startswith("win-"):
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if entry.file_size > MAX_FILE:
                    raise ValueError("ZIP member exceeds the supported size")
                mode = entry.external_attr >> 16
                yield (
                    entry.orig_filename,
                    stat.S_IFDIR if entry.is_dir() else (mode or stat.S_IFREG),
                    archive.read(entry),
                )
    elif target == "linux-amd64":
        with tarfile.open(fileobj=io.BytesIO(deb_payload(path)), mode="r:*") as archive:
            for entry in archive:
                if entry.isdir():
                    yield entry.name, stat.S_IFDIR, b""
                elif entry.issym():
                    yield entry.name, stat.S_IFLNK, entry.linkname.encode()
                elif entry.isfile():
                    yield entry.name, stat.S_IFREG, read_exact(archive.extractfile(entry), entry.size)
                else:
                    raise ValueError("unsupported Debian member type")
    else:
        yield from cpio_members(pkg_payload(path))


def inspect_package(path: Path, target: str) -> dict:
    deployment = Deployment(BUILD_TARGETS[target]["minimum_os"].split()[1]) if target == "macos-amd64" else None
    before = release.digest(path)
    files, metadata, directories, links, folded = {}, {}, set(), {}, set()
    sizes = {}
    total = 0
    for index, (raw_name, mode, data) in enumerate(members(path, target)):
        if index >= MAX_ENTRIES:
            raise ValueError("too many package members")
        name = member_name(raw_name)
        if not name:
            if not stat.S_ISDIR(mode):
                raise ValueError("empty package file name")
            continue
        if name in files or name in directories or (target.startswith("win-") and name.casefold() in folded):
            raise ValueError("duplicate package member")
        folded.add(name.casefold())
        if stat.S_ISDIR(mode):
            directories.add(name)
            continue
        total += len(data)
        sizes[name] = len(data)
        if name in files or total > MAX_TOTAL:
            raise ValueError("duplicate member or excessive package size")
        if stat.S_ISLNK(mode):
            link = data.decode("utf-8")
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), link))
            if link.startswith("/") and target == "linux-amd64":
                resolved = resolved.lstrip("/")
            elif link.startswith("/"):
                raise ValueError("package symlink escapes the package")
            if resolved == ".." or resolved.startswith("../") or "\\" in link:
                raise ValueError("package symlink escapes the package")
            links[name] = resolved
            files[name] = "symlink:" + link
        elif stat.S_ISREG(mode) or not stat.S_IFMT(mode):
            if target.startswith("win-") and PurePosixPath(name).suffix.lower() in (".exe", ".dll", ".pyd"):
                pe = int.from_bytes(data[60:64], "little") if len(data) >= 64 else 0
                machine = int.from_bytes(data[pe + 4 : pe + 6], "little")
                if (
                    data[:2] != b"MZ"
                    or pe < 64
                    or data[pe : pe + 4] != b"PE\0\0"
                    or machine != (0x14C if target == "win-i386" else 0x8664)
                ):
                    raise ValueError("package contains a foreign or invalid PE architecture")
            if "retrolarium-gui-regression" in name or release.private_game_data(
                name, data if name.lower().endswith(".json") else None
            ):
                raise ValueError(f"private game data cannot enter a release: {name}")
            if deployment:
                deployment.add(name, data)
            files[name] = sha(data)
            if name.endswith(".json") and len(data) <= 8 * 1024**2:
                metadata[name] = data
        else:
            raise ValueError("unsupported package member type")
    for destination in links.values():
        for _ in range(100):
            parts = destination.split("/")
            for index in range(1, len(parts) + 1):
                prefix = "/".join(parts[:index])
                if prefix in links:
                    destination = posixpath.join(links[prefix], *parts[index:])
                    break
            else:
                break
        else:
            raise ValueError("cyclic package symlink")
        if destination not in files and destination not in directories:
            raise ValueError("package symlink refers to an unpackaged file")
    suffix = "/Contents/Resources/BUILD-INFO.json" if target == "macos-amd64" else "/BUILD-INFO.json"
    infos = [name for name in metadata if name.endswith(suffix)]
    if len(infos) != 1:
        raise ValueError("package must contain exactly one application BUILD-INFO.json")
    info_path = infos[0]
    base = info_path.removesuffix("BUILD-INFO.json")
    info = json.loads(metadata[info_path])
    if not isinstance(info, dict):
        raise ValueError("BUILD-INFO.json must contain an object")
    if deployment and info.get("mach_o") != deployment.result():
        raise ValueError("Mach-O deployment evidence differs from the package")
    toolchains = base + "kit/retrolarium_kit/core/toolchains/manifest.json"
    manifest = json.loads(metadata[toolchains])
    host = TARGETS[target][0]
    toolbase = toolchains.removesuffix("manifest.json")
    declared = set()
    for component in manifest["components"].values():
        license_name = member_name(component.get("license_file"))
        if (
            not license_name.startswith("licenses/")
            or files.get(toolbase + license_name) != component.get("license_sha256")
            or sizes.get(toolbase + license_name) != component.get("license_size")
        ):
            raise ValueError("packaged Kit license differs from its manifest")
        if set(component["hosts"]) != {host}:
            raise ValueError("package carries another host's Kit declarations")
        for item in component["hosts"][host]["files"]:
            relative = member_name(item["package_path"])
            if files.get(toolbase + relative) != item["sha256"]:
                raise ValueError("packaged Kit payload differs from its manifest")
            declared.add(toolbase + relative)
        sources = component.get("corresponding_sources", {})
        if set(sources) - {host}:
            raise ValueError("package carries another host's corresponding source")
        for item in sources.values():
            relative = member_name(item["package_path"])
            if files.get(toolbase + relative) != item["sha256"]:
                raise ValueError("Kit corresponding source differs from its manifest")
            declared.add(toolbase + relative)
    for name in files:
        if name.startswith((toolbase + "payloads/", toolbase + "sources/")) and name not in declared:
            raise ValueError("package carries undeclared Kit payloads or sources")
    if release.digest(path) != before:
        raise ValueError("package changed while it was inspected")
    return {"sha256": before, "files": files, "base": base, "info": info, "target": target}


def record(package: dict) -> dict:
    info = package["info"]
    commits = info.get("base_commits") or {name: item["commit"] for name, item in info["sources"].items()}
    return {
        "sha256": package["sha256"],
        "payload_sha256": sha(canonical(package["files"])),
        "file_count": len(package["files"]),
        "sources": commits,
        "sdk_image": info["qt_sdk_image"],
    }


def write_json(path: Path, value: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(value, stream, indent=2)
        stream.write("\n")
    temporary.replace(path)


def prepare(out: Path, version: str) -> dict:
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-rc\.\d+)?", version):
        raise ValueError("invalid release version")
    result = {"schema": "retrolarium.release-matrix", "schema_version": 1, "version": version, "targets": {}}
    for target, (_, suffix) in TARGETS.items():
        name = f"RetrolariumStudio-{version}-{target}"
        package = inspect_package(out / (name + suffix), target)
        entry = {"archive": name + suffix, **record(package)}
        if target.startswith("win-"):
            installer = name + "-setup.exe"
            entry["installer"] = {"name": installer, "sha256": release.digest(out / installer)}
        result["targets"][target] = entry
    write_json(out / "release-manifest.json", result)
    return result


def read_setup_worker(path: Path, package: dict, sevenzip: str) -> bytes:
    expected_names = {"$PLUGINSDIR/setup.exe"}
    if "longreach_crt" not in package["info"]:
        expected_names.update(
            {
                "$PLUGINSDIR/Retrolarium.Setup.CRT/msvcr100.dll",
                "$PLUGINSDIR/Retrolarium.Setup.CRT/Retrolarium.Setup.CRT.manifest",
            }
        )
    else:
        verify_crt_payload(package)
    listing = subprocess.run(
        [sevenzip, "l", "-tnsis", "-slt", "-ba", str(path)], capture_output=True, text=True, check=True
    )
    raw_names = [line[7:] for line in listing.stdout.splitlines() if line.startswith("Path = ")]
    normalized = {name.replace("\\", "/"): name for name in raw_names}
    names = set(normalized)
    if names != expected_names or len(raw_names) != len(expected_names):
        raise ValueError("styled bootstrap contains unexpected files")
    worker = None
    for name in sorted(names):
        data = subprocess.run(
            [sevenzip, "x", "-tnsis", "-so", str(path), normalized[name]], capture_output=True, check=True
        ).stdout
        if name.endswith("/setup.exe"):
            worker = data
        elif package["files"].get(package["base"] + name.removeprefix("$PLUGINSDIR/")) != sha(data):
            raise ValueError("bootstrap CRT differs from the application package")
    assert worker is not None
    return worker


def verify_windows_installer(path: Path, package: dict, version: str, sevenzip: str) -> None:
    from check_setup_binary import check

    check(path)
    with tempfile.TemporaryDirectory(prefix="retrolarium-release-") as temporary:
        worker = Path(temporary) / "setup.exe"
        worker.write_bytes(read_setup_worker(path, package, sevenzip))
        check(worker)
        actual_version, payload = release.read_setup_payload(worker)
        expected = {name.removeprefix(package["base"]): value for name, value in package["files"].items()}
        if actual_version != version or payload != expected:
            raise ValueError("styled installer differs from the portable archive")


def verify_review(target: str, package: dict) -> None:
    release.require_release_qualified(package["info"])
    if package["info"].get("release_qualified", package["info"].get("public_release_qualified")) is not True:
        raise ValueError("four-platform package has no explicit public-release qualification")
    info = package["info"]
    review = check_sdk_review(target, info["qt_sdk_image"])
    verify_build_identity(target, review, info.get("longreach"), info.get("build_host"))
    if target.startswith("win-"):
        verify_windows_sdk(target, info["qt_sdk_image"], info.get("longreach_crt"))
        verify_crt_payload(package)
        if package["files"].get(package["base"] + "licenses/Longreach-CRT-LICENSE.txt") != review["crt_license_sha256"]:
            raise ValueError("Longreach CRT license differs from the reviewed SDK")
    verify_notice_files(package)


def sdk_record(target: str) -> dict:
    """The image-to-recipe mapping is available even for a local, pending RC."""
    reviews = json.loads((release.STUDIO / "packaging/release-qualification.json").read_text(encoding="utf-8"))
    if reviews.get("schema") != "retrolarium.release-qualification" or reviews.get("schema_version") != 1:
        raise ValueError("unsupported SDK qualification record")
    return reviews["targets"][target]


def check_sdk_image(image: str, revision: str, crt_revision: str | None = None) -> None:
    """Check the immutable image ID and any revision recorded by its producer."""
    data = json.loads(subprocess.check_output(["docker", "image", "inspect", image]))[0]
    if data["Id"] != image:
        raise ValueError("SDK image identity mismatch")
    labels = data["Config"].get("Labels") or {}
    key = "org.opencontainers.image.revision"
    if crt_revision is not None:
        revisions = [value for label, value in labels.items() if label.endswith(".longreach-crt.revision")]
        if labels.get(key) != revision or revisions != [crt_revision]:
            raise ValueError("Missing or mismatched Windows SDK recipe labels")
    if key in labels and labels[key] != revision:
        raise ValueError("SDK image Longreach revision differs from the selected recipe")


def sdk_revision(target: str, image: str) -> str:
    review = sdk_record(target)
    revision = review.get("longreach_commit")
    if review.get("sdk_image") != image or not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError(f"{target}: missing Longreach revision or different SDK image")
    return revision


def _mac_version(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", value):
        raise ValueError("Invalid macOS build host version")
    parts = value.split(".")
    return int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) == 3 else 0


def verify_mac_host(expected: dict | None, actual: dict | None) -> None:
    if not isinstance(expected, dict) or not isinstance(actual, dict) or actual.get("system") != "Darwin":
        raise ValueError("Missing approved macOS build host or actual Darwin host")
    recipe = expected.get("recipe")
    if recipe == "docker":
        fields = ("docker_server",)
    elif recipe == "native":
        fields = ("xcode", "host_sdk")
    else:
        raise ValueError("Unknown macOS build host recipe")
    current = _mac_version(actual.get("macos"))
    if "macos_min" in expected or "macos_max" in expected:
        lower = _mac_version(expected.get("macos_min"))
        upper = _mac_version(expected.get("macos_max"))
        if "macos" in expected or not lower <= current <= upper:
            raise ValueError("macOS build host version differs from qualification")
    else:
        fields += ("macos",)
    for key in ("model", "architecture", "recipe", *fields):
        value = expected.get(key)
        if not isinstance(value, str) or not value.strip() or actual.get(key) != value:
            raise ValueError(f"macOS build host differs from qualification: {key}")
    vm = expected.get("virtualized")
    if not isinstance(vm, bool) or actual.get("virtualized") is not vm:
        raise ValueError("macOS build host virtualization differs from qualification")


def verify_build_identity(target: str, review: dict, longreach: dict | None, build_host: dict | None) -> None:
    commit = longreach.get("commit") if isinstance(longreach, dict) else None
    if (
        not isinstance(commit, str)
        or not re.fullmatch(r"[a-f0-9]{40}", commit)
        or commit != review.get("longreach_commit")
    ):
        raise ValueError(f"{target}: missing or mismatched Longreach revision")
    if longreach.get("status"):
        raise ValueError(f"{target}: Longreach checkout has local changes")
    if target == "macos-amd64":
        verify_mac_host(review.get("build_host"), build_host)


def check_sdk_review(target: str, sdk_image: str) -> dict:
    """Shared by package producers and the independent release verifier."""
    review = sdk_record(target)
    if review["status"] != "reviewed" or review["sdk_image"] != sdk_image:
        raise ValueError(f"{target}: SDK redistribution/relinking review is pending or names another image")
    evidence = review.get("evidence", [])
    if not evidence:
        raise ValueError("SDK review must name checked-in evidence")
    for item in evidence:
        name = member_name(item["path"])
        if not name.startswith("packaging/reviews/") or release.digest(release.STUDIO / name) != item["sha256"]:
            raise ValueError("SDK review evidence is missing or changed")
    return review


def verify_windows_sdk(target: str, image: str, crt: dict | None) -> None:
    profile = BUILD_TARGETS[target]
    review = sdk_record(target)
    if isinstance(crt, dict):
        crt = {name: crt.get(name) for name in ("revision", "profile", "manifest_sha256")}
    if (
        image != profile["sdk_image"]
        or image != review.get("sdk_image")
        or not crt
        or crt != profile.get("longreach_crt")
        or crt != review.get("longreach_crt")
        or profile["crt_license_sha256"] != review.get("crt_license_sha256")
    ):
        raise ValueError(f"{target}: CRT receipt, SDK image or license differs from the Windows pins")


def public_build_qualification(
    target: str,
    image: str,
    sources: dict,
    longreach: dict | None = None,
    build_host: dict | None = None,
    *,
    crt: dict | None = None,
) -> None:
    if set(sources) != {"studio", "core", "kit"} or any(
        record.get("status") != "" or not re.fullmatch(r"[0-9a-f]{40}", record.get("commit", ""))
        for record in sources.values()
    ):
        raise ValueError("public LLVM builds require clean Studio, Core and Kit sources")
    review = check_sdk_review(target, image)
    verify_build_identity(target, review, longreach, build_host)
    if target.startswith("win-"):
        verify_windows_sdk(target, image, crt)


def verify_crt_payload(package: dict) -> None:
    target, info, base, files = (package[key] for key in ("target", "info", "base", "files"))
    arch = BUILD_TARGETS[target].get("worker_arch")
    crt = info.get("longreach_crt")
    if (
        not arch
        or info.get("architecture") != arch
        or info.get("target") != target
        or not isinstance(crt, dict)
        or crt.get("profile") != "xp-" + arch
        or not re.fullmatch("[0-9a-f]{40}", str(crt.get("revision")))
        or not re.fullmatch("[0-9a-f]{64}", str(crt.get("manifest_sha256")))
    ):
        raise ValueError("Invalid Longreach CRT package identity")
    if base + "licenses/Longreach-CRT-LICENSE.txt" not in files or any(
        PurePosixPath(name).name.casefold()
        in {"msvcr100.dll", "msvcrt.dll", "microsoft-vc2010-eula.rtf", "retrolarium.setup.crt.manifest"}
        for name in files
    ):
        raise ValueError("Unexpected Longreach CRT runtime or license inventory")


def verify_notice_files(package: dict) -> None:
    for path in (release.STUDIO / "resources/licenses").rglob("*"):
        if path.is_file() and package["files"].get(
            package["base"] + "licenses/" + path.relative_to(release.STUDIO / "resources/licenses").as_posix()
        ) != release.digest(path):
            raise ValueError(f"package has a missing or changed runtime notice: {path.name}")
    for name in ("LICENSE", "THIRD-PARTY.md"):
        installed = "LICENSE.txt" if name == "LICENSE" else "THIRD-PARTY.txt"
        expected = release.digest(release.STUDIO / name)
        if name == "THIRD-PARTY.md" and "longreach_crt" in package["info"]:
            expected = sha(longreach_notices(release.STUDIO / name))
        if package["files"].get(package["base"] + installed) != expected:
            raise ValueError(f"package has a missing or changed {installed}")


def verify_runtime_contract(package: dict) -> None:
    target, base, files = package["target"], package["base"], package["files"]
    executable_base = base.removesuffix("Resources/") + "MacOS/" if target == "macos-amd64" else base
    extension = ".exe" if target.startswith("win-") else ""
    native = [executable_base + "retrolarium-studio" + extension]
    native += [
        executable_base + "tools/" + name + extension
        for name in ("rlcore", "retrolarium-flicky-level-writer", "retrolarium-ymfm-renderer")
    ]
    mame = base + "mame/consoles" + (".exe" if target.startswith("win-") or target == "macos-amd64" else "")
    for name in [*native, mame, base + "python/python.exe", base + "kit/rltool.py"]:
        if name not in files or files[name].startswith("symlink:"):
            raise ValueError(f"release is missing a required runtime file: {name}")
    # Studio resolves bundled resources from the executable directory.
    # Check aliases in the delivered archive, independently of staging.
    if target == "linux-amd64":
        if files.get(base + "mame/consoles.exe") != "symlink:consoles":
            raise ValueError("Studio cannot locate the bundled Linux emulator")
    elif target == "macos-amd64":
        for name in ("kit", "python", "mame", "THIRD-PARTY.txt"):
            if files.get(executable_base + name) != "symlink:../Resources/" + name:
                raise ValueError(f"Studio cannot locate the bundled macOS resource: {name}")


def notes(out: Path, sevenzip: str = "7zz") -> None:
    manifest = json.loads((out / "release-manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema") != "retrolarium.release-matrix" or manifest.get("schema_version") != 1:
        raise ValueError("unsupported release matrix")
    version = manifest["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-rc\.\d+)?", version) or set(manifest["targets"]) != set(TARGETS):
        raise ValueError("release must contain the exact four-platform matrix")
    project_version = re.search(
        r"project\([^)]*VERSION\s+(\d+\.\d+\.\d+)", (release.STUDIO / "CMakeLists.txt").read_text(), re.S
    ).group(1)
    if version.split("-")[0] != project_version:
        raise ValueError("release version differs from the Studio source")
    release.verify_core_ref()
    kit = release.verify_kit_ref()
    source_state = release.sources()
    expected_sources = {name.lower(): item["commit"] for name, item in source_state.items()}
    expected_sources["kit"] = kit
    if (
        any(item["changes"] for item in source_state.values())
        or release.git(release.STUDIO.parent / "retrolarium-kit", "status", "--porcelain").strip()
    ):
        raise ValueError("release requires clean coordinated Studio, Core and Kit sources")
    assets = {}
    sdk_revisions = {}
    for target, (_, suffix) in TARGETS.items():
        entry = manifest["targets"][target]
        name = f"RetrolariumStudio-{version}-{target}"
        if entry["archive"] != name + suffix:
            raise ValueError("unexpected release archive name")
        package = inspect_package(out / entry["archive"], target)
        verify_review(target, package)
        verify_runtime_contract(package)
        if record(package) != {key: entry[key] for key in record(package)}:
            raise ValueError("release package differs from the inspected manifest")
        info = package["info"]
        if info.get("minimum_os") != BUILD_TARGETS[target]["minimum_os"]:
            raise ValueError("Package minimum OS differs from the target contract")
        changes = info.get("source_changes")
        if (
            record(package)["sources"] != expected_sources
            or info.get("version") != version
            or not isinstance(changes, dict)
            or set(changes) != set(expected_sources)
            or any(changes.values())
        ):
            raise ValueError("release package has stale or dirty source provenance")
        assets[entry["archive"]] = entry["sha256"]
        sdk_revisions[target] = info["longreach"]["commit"]
        if target.startswith("win-"):
            setup = entry["installer"]
            if setup["name"] != name + "-setup.exe" or release.digest(out / setup["name"]) != setup["sha256"]:
                raise ValueError("release installer changed")
            verify_windows_installer(out / setup["name"], package, version, sevenzip)
            assets[setup["name"]] = setup["sha256"]
    from package_sources import source_index

    sources_md = source_index(expected_sources, sdk_revisions)
    changes = release.changelog_section(
        (release.STUDIO / "CHANGELOG.md").read_text(encoding="utf-8"), version.split("-")[0]
    )
    (out / "SOURCES.md").write_text(sources_md, encoding="utf-8", newline="\n")
    (out / "SHA256SUMS.txt").write_text(
        "".join(digest + "  " + name + "\n" for name, digest in sorted(assets.items())), encoding="ascii"
    )
    requirements = "\n".join(f"- `{target}`: {profile['minimum_os']}" for target, profile in BUILD_TARGETS.items())
    text = f"# Retrolarium Studio {version}\n\n{changes}\n\n## Packages\n\n{requirements}\n\nBring your own ROMs. See SOURCES.md for build inputs and each package’s README and BUILD-INFO.json for runtime requirements.\n\n## SHA-256\n\n| File | SHA-256 |\n| --- | --- |\n"
    text += "".join(f"| {name} | {digest} |\n" for name, digest in sorted(assets.items()))
    (out / "release-notes.md").write_text(text, encoding="utf-8")
