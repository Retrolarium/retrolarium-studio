"""Produce Debian and real BOM-backed macOS component installers on Linux."""

import gzip
import os
import plistlib
import shutil
import subprocess
import xml.etree.ElementTree as ET
from posix_worker import ROOT, OUT, CACHE, LLVM, run, unpack


def odc_payload(root, output, epoch):
    paths = [root, *sorted(root.rglob("*"))]
    with output.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=epoch) as stream:
        for inode, path in enumerate([*paths, None], 1):
            if path is None:
                name, mode, body = "TRAILER!!!", 0, b""
            else:
                name = "." if path == root else "./" + path.relative_to(root).as_posix()
                mode = path.lstat().st_mode
                body = (
                    os.readlink(path).encode() if path.is_symlink() else (path.read_bytes() if path.is_file() else b"")
                )
            encoded = name.encode() + b"\0"
            fields = (
                (0, 6),
                (inode, 6),
                (mode, 6),
                (0, 6),
                (0, 6),
                (1, 6),
                (0, 6),
                (epoch, 11),
                (len(encoded), 6),
                (len(body), 11),
            )
            header = "070707" + "".join(f"{value:0{width}o}" for value, width in fields)
            if len(header) != 76:
                raise ValueError("cpio field overflow")
            stream.write(header.encode() + encoded + body)


def link_studio_resources(target, app):
    """Match ToolLocator's executable-relative paths without duplicating payloads."""
    if target == "linux-amd64":
        (app / "mame/consoles.exe").symlink_to("consoles")
    elif target == "macos-amd64":
        executable_dir = app / "Contents/MacOS"
        for name in ("kit", "python", "mame", "THIRD-PARTY.txt"):
            (executable_dir / name).symlink_to("../Resources/" + name)


def package(target, stage, app, provenance, delivery):
    link_studio_resources(target, app)
    version = provenance["version"]
    epoch = int(provenance["source_date_epoch"])
    # Windows bind mounts commonly expose checkout sources as mode 0777.
    # Installed metadata and modules must not inherit those synthetic modes.
    for path in [stage, *stage.rglob("*")]:
        if path.is_symlink():
            continue
        if path.is_dir():
            path.chmod(0o755)
        elif path.is_file():
            with path.open("rb") as stream:
                magic = stream.read(4)
            executable = magic[:2] == b"#!" or magic in (b"\x7fELF", b"\xcf\xfa\xed\xfe")
            path.chmod(0o755 if executable else 0o644)
    if target == "linux-amd64":
        binary = stage / "usr/bin/retrolarium-studio"
        binary.parent.mkdir(parents=True)
        binary.symlink_to("/opt/retrolarium-studio/retrolarium-studio")
        desktop = stage / "usr/share/applications/retrolarium-studio.desktop"
        desktop.parent.mkdir(parents=True)
        desktop.write_text(
            (ROOT / "resources/brand/linux/retrolarium.desktop")
            .read_text()
            .replace("Name=Retrolarium\n", "Name=Retrolarium Studio\n")
            .replace("Exec=retrolarium %F", "Exec=/usr/bin/retrolarium-studio %f")
        )
        icons = stage / "usr/share/icons/hicolor"
        shutil.copytree(ROOT / "resources/brand/linux/hicolor", icons)
        for path in [icons, *icons.rglob("*")]:
            path.chmod(0o755 if path.is_dir() else 0o644)
        check = OUT / "dependency-work"
        (check / "debian").mkdir(parents=True, exist_ok=True)
        (check / "debian/control").write_text(
            "Source: retrolarium-studio\nSection: editors\nPriority: optional\nMaintainer: Retrolarium\n\nPackage: retrolarium-studio\nArchitecture: amd64\nDescription: Retrolarium Studio\n"
        )
        from elf_requirements import inspect, private_shlibs

        executables, _, _ = inspect(app)
        # SDL, Python and ncurses are private package libraries. Inspect their
        # own dependencies, without requiring duplicate system copies.
        (check / "debian/shlibs.local").write_text(private_shlibs(executables))
        control = stage / "DEBIAN"
        control.mkdir()
        library_paths = sorted({str(path.parent) for path in executables if ".so" in path.name})
        args = [
            "dpkg-shlibdeps",
            "-O",
            "-xretrolarium-studio",
            *["-l" + directory for directory in library_paths],
            *["-e" + str(path) for path in executables if not path.is_symlink()],
        ]
        deps = (
            subprocess.check_output(args, cwd=check, text=True).strip().split("=", 1)[1]
            + ", ca-certificates, pulseaudio-utils | alsa-utils"
        )
        deb_version = version.replace("-rc.", "~rc").replace("-local", "~local")
        (control / "control").write_text(
            f"Package: retrolarium-studio\nVersion: {deb_version}\nArchitecture: amd64\nMaintainer: Retrolarium\nSection: editors\nPriority: optional\nDepends: {deps}\nDescription: Retrolarium Studio\n Built through Longreach Qt with LLVM.\n"
        )
        for path in [stage, *stage.rglob("*")]:
            os.utime(path, (epoch, epoch), follow_symlinks=False)
        artifact = delivery / f"RetrolariumStudio-{version}-{target}.deb"
        run("dpkg-deb", "--build", "--root-owner-group", "-Zxz", stage, artifact)
        return artifact
    contents = app / "Contents"
    bundle_info = plistlib.loads((contents / "Info.plist").read_bytes())
    bundle_info.update(
        CFBundleShortVersionString=version.split("-")[0],
        CFBundleVersion=version.replace("-rc.", "fc") if "-rc." in version else version.split("-")[0],
        LSMinimumSystemVersion=provenance["minimum_os"].split()[1],
        NSHighResolutionCapable=True,
    )
    (contents / "Info.plist").write_bytes(plistlib.dumps(bundle_info))
    from posix_runtime import remove_mach_signature

    for path in app.rglob("*"):
        if path.is_file() and not path.is_symlink():
            remove_mach_signature(path)
    # Signature removal can change a rebuilt assembler. Keep the final manifest
    # exact, and record unsigned output; never disable runtime hash validation.
    import json
    from posix_worker import sha

    tools = contents / "Resources/kit/retrolarium_kit/core/toolchains"
    manifest = json.loads((tools / "manifest.json").read_text())
    for component in manifest["components"].values():
        for item in component["hosts"]["macos-x86_64"]["files"]:
            file = tools / item["package_path"]
            item.update(sha256=sha(file), size=file.stat().st_size)
    (tools / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    work = OUT / "component-package"
    work.mkdir(exist_ok=True)
    unpack(OUT / "inputs/bomutils.tar.gz", CACHE / "bomutils")
    run("make", "mkbom", "CXX=" + LLVM + "clang++", cwd=CACHE / "bomutils")
    run(CACHE / "bomutils/build/bin/mkbom", "-u", "0", "-g", "0", stage, work / "Bom")
    odc_payload(stage, work / "Payload", epoch)
    info = ET.Element(
        "pkg-info",
        {
            "format-version": "2",
            "identifier": "org.retrolarium.studio",
            "version": version,
            "install-location": "/",
            "auth": "root",
            "relocatable": "false",
            "overwrite-permissions": "true",
        },
    )
    files = [p for p in stage.rglob("*") if p.is_file() or p.is_symlink()]
    ET.SubElement(
        info,
        "payload",
        {"numberOfFiles": str(len(files)), "installKBytes": str(sum(p.lstat().st_size for p in files) // 1024 + 1)},
    )
    ET.ElementTree(info).write(work / "PackageInfo", encoding="utf-8", xml_declaration=True)
    for path in work.iterdir():
        os.utime(path, (epoch, epoch))
    artifact = delivery / f"RetrolariumStudio-{version}-{target}.pkg"
    run("xar", "--compression=none", "-cf", artifact, "Bom", "PackageInfo", "Payload", cwd=work)
    return artifact
