"""Assemble an single-architecture Windows package from build outputs."""

import json
import shutil
import sys
from pathlib import Path
from common import sha256
from pe import inspect

HOSTS = {"x86": "windows-x86", "x64": "windows-x86_64"}
NATIVE = ["retrolarium-studio", "retrolarium-flicky-level-writer", "retrolarium-ymfm-renderer", "rlcore"]


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def build_info_text(info):
    status = (
        "Public release package."
        if info["release_qualified"]
        else "Local acceptance package; public-release qualification pending."
    )
    lines = [info["version"]]
    lines.extend(name + ": " + commit for name, commit in info["base_commits"].items())
    lines.extend(["LLVM SDK: " + info["qt_sdk_image"], status])
    return "\n".join(lines) + "\n"


def select_host(manifest, host_name):
    """Prepare a source-only manifest for the selected Longreach host."""
    manifest["distribution"] = {host_name: manifest["distribution"][host_name]}
    for component in manifest["components"].values():
        host = component["hosts"][host_name]
        component["hosts"] = {host_name: host}
        host["files"] = [f for f in host["files"] if Path(f["package_path"]).name.lower() != "msvcr100.dll"]


def stage_longreach_kit(arch, image, out=Path("/out"), sources=Path("/source")):
    # The input is a Git archive of the exact Kit revision.
    # No prebuilt payloads or source archives from other hosts enter the kit.
    kit = sources / "retrolarium-kit"
    source = kit / "src/retrolarium_kit"
    destination = out / "kit-stage/src/retrolarium_kit"

    def skip(path, names):
        return {"sources", "payloads"} if Path(path) == source / "core/toolchains" else set()

    shutil.copytree(source, destination, ignore=skip)
    tools = destination / "core/toolchains"
    return stage_toolchains(arch, image, out, kit, tools, longreach_crt=True)


def stage_toolchains(arch, image, out, kit, tools, *, longreach_crt=False):
    manifest = json.loads((tools / "manifest.json").read_text())
    rebuilt = json.loads((out / "toolchains/build.json").read_text())
    if longreach_crt:
        select_host(manifest, HOSTS[arch])
    staged = set()
    for component in manifest["components"].values():
        host = component["hosts"][HOSTS[arch]]
        if not longreach_crt:
            crt_rel = (
                "payloads/" + HOSTS[arch] + "/" + next(iter(host["commands"].values())).split("/")[0] + "/msvcr100.dll"
            )
            if not any(record["package_path"] == crt_rel for record in host["files"]):
                host["files"].append(
                    {
                        "package_path": crt_rel,
                        "install_path": Path(crt_rel).relative_to(Path("payloads") / HOSTS[arch]).as_posix(),
                        "executable": False,
                    }
                )
        for record in host["files"]:
            rel = Path(record["package_path"])
            parts = rel.parts
            if parts[:2] != ("payloads", HOSTS[arch]):
                continue
            source = out / "toolchains" / Path(*parts[2:])
            if longreach_crt:
                key = Path(*parts[2:]).as_posix()
                if not source.is_file() or rebuilt["files"].get(key) != sha256(source):
                    raise ValueError(f"Assembler does not match the build receipt: {key}")
                staged.add(key)
            elif rel.name.lower() == "msvcr100.dll":
                source = out / "crt/msvcr100.dll"
            if not source.is_file():
                raise ValueError("Missing rebuilt assembler payload: " + str(rel))
            copy(source, tools / rel)
            record.update(size=source.stat().st_size, sha256=sha256(source))
        if "corresponding_sources" in component:
            source = rebuilt["asl_source"]
            component["corresponding_sources"] = {HOSTS[arch]: source}
            # Ship exactly the corresponding archive for the rebuilt ASL variant.
            sources = tools / "sources"
            if sources.exists():
                shutil.rmtree(sources)
            copy(out / "toolchains/asl-source.tar.gz", tools / source["package_path"])
    if longreach_crt and staged != rebuilt["files"].keys():
        raise ValueError("Rebuilt toolchain inventory differs from Kit manifest")
    manifest["host_build_environments"] = {
        HOSTS[arch]: {
            "compiler": "LLVM 21.1.8",
            "builder_image": image,
            "recipe": "tools/build/win_longreach.py" if longreach_crt else "tools/build/win.py",
            "source_commits": rebuilt["source_commits"],
        }
    }
    # Every assembler and adjacent CRT is described by the rebuilt manifest.
    (tools / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    sys.path.insert(0, str(kit / "tools"))
    from package_kit import validate_staged_host

    validate_staged_host(tools, HOSTS[arch])
    return rebuilt


def stage(
    arch,
    provenance,
    *,
    out=Path("/out"),
    sources=Path("/source"),
    kit_stage=Path("/kit-stage"),
    build_root=Path("/build"),
    recipe=Path("/recipe"),
    inputs=Path("/inputs"),
    styled=False,
    longreach_crt=False,
):
    if provenance.get("release_qualified"):
        if not longreach_crt or not provenance.get("longreach_crt") or not provenance.get("longreach") or not styled:
            raise ValueError("Public Windows builds require the coordinated Longreach CRT and styled installer")
        sys.path.insert(0, str(sources / "retrolarium-studio/tools"))
        from build_targets import windows_target
        from release_matrix import public_build_qualification

        public_build_qualification(
            windows_target(arch),
            provenance["images"][arch],
            provenance["sources"],
            provenance["longreach"],
            crt=provenance["longreach_crt"],
        )
    out = Path(out)
    root = out / "package"
    app = root / "RetrolariumStudio"
    # Replacing a generated package is confined to this owned staging directory.
    # Builds must not target an installation directory.
    if root.exists():
        if not (root / ".retrolarium-staging").exists():
            raise ValueError("Refusing to replace unmarked package directory")
        shutil.rmtree(root)
    root.mkdir()
    (root / ".retrolarium-staging").write_text("Windows LLVM staging\n")
    app.mkdir()
    native = json.loads((out / "native/artifacts.json").read_text())
    for name in NATIVE:
        item = native[name]
        source = out / item["path"]
        if sha256(source) != item["sha256"]:
            raise ValueError("Native artifact changed: " + name)
        copy(source, app / (name + ".exe" if name == "retrolarium-studio" else "tools/" + name + ".exe"))
    shutil.copytree(out / "python", app / "python")
    shutil.copytree(out / "mame", app / "mame")
    runtime = "yy" if longreach_crt else "runtime"
    copy(out / runtime / "retrolarium_yy.dll", app / "mame/retrolarium_yy.dll")
    kit = sources / "retrolarium-kit"
    core = sources / "retrolarium-core"
    studio = sources / "retrolarium-studio"
    shutil.copytree(kit_stage / "src/retrolarium_kit", app / "kit/retrolarium_kit")
    names = [
        name
        for name in provenance["sources"]["core"]["tracked_files"]
        if Path(name).is_relative_to("python/retrolarium_core")
    ]
    for name in filter(None, names):
        copy(core / name, app / "kit" / Path(name).relative_to("python"))
    copy(out / native["rlcore"]["path"], app / "kit/retrolarium_core/_core" / HOSTS[arch] / "rlcore.exe")
    sys.path.insert(0, str(studio / "tools"))
    from package_bootstrap import write_kit_entrypoint

    write_kit_entrypoint(app / "kit")
    qualified = provenance.get("release_qualified") is True
    tools = app / "kit/retrolarium_kit/core/toolchains"
    if longreach_crt:
        rebuilt = json.loads((out / "kit.json").read_text())["artifacts"]
        if sha256(tools / "manifest.json") != rebuilt["manifest_sha256"]:
            raise ValueError("Staged Kit manifest changed")
        for key, digest in rebuilt["files"].items():
            if sha256(tools / "payloads" / HOSTS[arch] / key) != digest:
                raise ValueError("Staged Kit tool changed: " + key)
    else:
        rebuilt = stage_toolchains(arch, provenance["images"][arch], out, kit, tools)
    copy(studio / "LICENSE", app / "LICENSE.txt")
    if longreach_crt:
        from build_targets import longreach_notices

        (app / "THIRD-PARTY.txt").write_bytes(longreach_notices(studio / "THIRD-PARTY.md"))
    else:
        copy(studio / "THIRD-PARTY.md", app / "THIRD-PARTY.txt")
    shutil.copytree(studio / "resources/licenses", app / "licenses")
    copy(recipe / "YY-Thunks-LICENSE.txt", app / "licenses/YY-Thunks-LICENSE.txt")
    if longreach_crt:
        copy(Path("/opt/h5/LICENSE"), app / "licenses/Longreach-CRT-LICENSE.txt")
    else:
        copy(out / "crt/EULA.rtf", app / "licenses/Microsoft-VC2010-EULA.rtf")
    copy(inputs / "certifi-LICENSE.txt", app / "licenses/certifi-LICENSE.txt")
    source_licenses = {
        "python": ["LICENSE"],
        "openssl": ["LICENSE.txt"],
        "ffi": ["LICENSE"],
        "bzip2-1.0.8": ["LICENSE"],
        "xz-5.2.5": ["COPYING", "COPYING.LGPLv2.1", "COPYING.GPLv2", "COPYING.GPLv3"],
        "sdl-source": ["LICENSE.txt"],
        "zlib": ["LICENSE.md"],
        "zstd-1.5.7": ["LICENSE"],
        "mpdecimal-4.0.0": ["COPYRIGHT.txt"],
    }
    for source, files in source_licenses.items():
        parent = build_root / "longreach" if longreach_crt and source in ("openssl", "ffi") else build_root
        found = [parent / source / name for name in files if (parent / source / name).is_file()]
        if not found:
            raise ValueError("Missing source notice: " + source)
        for path in found:
            copy(path, app / "licenses/runtime" / source / path.name)
    sqlite_header = "longreach/sqlite/sqlite3.h" if longreach_crt else "sqlite-3.50.4.0/sqlite3.h"
    sqlite_notice = (
        (build_root / sqlite_header)
        .read_text()
        .split("*************************************************************************", 1)[0]
    )
    (app / "licenses/runtime/SQLite-public-domain.txt").write_text(sqlite_notice.rstrip() + "\n*/\n")
    copy(build_root / "nsis/COPYING", app / "licenses/NSIS-COPYING.txt")
    from build_targets import TARGETS, windows_target

    target = windows_target(arch)
    info = dict(
        provenance,
        base_commits={name: record["commit"] for name, record in provenance["sources"].items()},
        source_changes={name: record["status"] for name, record in provenance["sources"].items()},
        qt_sdk_image=provenance["images"][arch],
        architecture=arch,
        target=target,
        minimum_os=TARGETS[target]["minimum_os"],
        host=HOSTS[arch],
        local_only=not qualified,
        release_qualified=qualified,
        qualification_pending=[]
        if qualified
        else ["LLVM SDK attribution/relinking review", "public release acceptance"],
        compiler="LLVM 21.1.8",
        minimum_windows=TARGETS[target]["minimum_os"].removeprefix("Windows ").split(" (", 1)[0],
        components={"python": "3.14.6", "openssl": "3.5.7", "mame": "0.289", "sdl": "2.32.10"},
        assembler_build=rebuilt,
        security_tests_local=False,
    )
    (app / "BUILD-INFO.json").write_text(json.dumps(info, indent=2) + "\n")
    (app / "BUILD-INFO.txt").write_text(build_info_text(info), encoding="utf-8")
    from package_readme import write_readme

    write_readme(app, info, target)
    records = {}
    for p in list(app.rglob("*")):
        if p.suffix.lower() not in {".exe", ".dll", ".pyd"}:
            continue
        entry = inspect(p)
        if entry["bits"] != (32 if arch == "x86" else 64):
            raise ValueError("Foreign PE architecture: " + str(p))
        if longreach_crt:
            if p.name.lower() in ("msvcr100.dll", "msvcrt.dll"):
                raise ValueError("Unexpected CRT payload: " + str(p))
        elif "msvcr100.dll" in entry["imports"] and not (p.parent / "msvcr100.dll").exists():
            copy(out / "crt/msvcr100.dll", p.parent / "msvcr100.dll")
    for p in app.rglob("*"):
        if p.suffix.lower() in {".exe", ".dll", ".pyd"}:
            entry = inspect(p)
            bad = [
                n for n in entry["imports"] if n.startswith(("api-ms-", "ext-ms-", "vcruntime")) or n == "ucrtbase.dll"
            ]
            if bad:
                raise ValueError("Unresolved modern runtime imports: " + str(p) + ": " + str(bad))
            records[p.relative_to(app).as_posix()] = entry
    (out / "pe-inventory.json").write_text(json.dumps(records, indent=2) + "\n")
    if styled and not longreach_crt:
        from styled_installer import stage_runtime

        stage_runtime(app, out / "crt/msvcr100.dll", arch)
    inventory = {p.relative_to(app).as_posix(): sha256(p) for p in sorted(app.rglob("*")) if p.is_file()}
    (out / "package-inventory.json").write_text(json.dumps(inventory, indent=2) + "\n")
    return app, inventory


def nsis_escape(value):
    return value.replace("$", "$$").replace('"', '$\\"')
