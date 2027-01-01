"""Synthetic package contracts; refusal cases run in GitHub CI only."""

import gzip
import io
import json
from pathlib import Path
import stat
import struct
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release
import release_matrix as matrix


def ar_member(name, data):
    header = f"{name + '/':<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode()
    return header + data + (b"\n" if len(data) % 2 else b"")


def cpio_file(name, data, inode):
    name = name.encode() + b"\0"
    return (
        f"070707{0:06o}{inode:06o}{stat.S_IFREG | 0o644:06o}{0:06o}{0:06o}{1:06o}{0:06o}{0:011o}{len(name):06o}{len(data):011o}".encode()
        + name
        + data
    )


def write_package(path, target, files):
    if target.startswith("win-"):
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
    elif target == "linux-amd64":
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            for name, data in files.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
        path.write_bytes(
            b"!<arch>\n" + ar_member("debian-binary", b"2.0\n") + ar_member("data.tar.gz", stream.getvalue())
        )
    else:
        cpio = b"".join(cpio_file(name, data, i) for i, (name, data) in enumerate(files.items(), 1))
        payload = gzip.compress(cpio + cpio_file("TRAILER!!!", b"", len(files) + 1))
        toc = f'<xar><toc><file><name>Payload</name><data><offset>0</offset><length>{len(payload)}</length><archived-checksum style="sha256">{matrix.sha(payload)}</archived-checksum></data></file></toc></xar>'.encode()
        compressed = zlib.compress(toc)
        path.write_bytes(struct.pack(">4sHHQQI", b"xar!", 28, 1, len(compressed), len(toc), 0) + compressed + payload)


def thin_macho(minimum, modern=True):
    command = struct.pack("<6I", 0x32, 24, 1, minimum, 0, 0) if modern else struct.pack("<4I", 0x24, 16, minimum, 0)
    return struct.pack("<8I", 0xFEEDFACF, 0x1000007, 3, 2, 1, len(command), 0, 0) + command


def universal(second):
    first = thin_macho(0x0A0900, False)
    return (
        struct.pack(">II", 0xCAFEBABE, 2)
        + struct.pack(">5I", 0x1000007, 3, 48, len(first), 0)
        + struct.pack(">5I", 0x1000007, 3, 48 + len(first), len(second), 0)
        + first
        + second
    )


class DeploymentTests(unittest.TestCase):
    def test_both_deployment_commands(self):
        scan = matrix.Deployment("10.13")
        scan.add("framework", universal(thin_macho(0x0A0D00)))
        self.assertEqual(scan.result(), {"minos": "10.13", "slices": 2, "path": "framework"})

    def test_newer_thin_or_second_slice_is_rejected(self):
        newer = thin_macho(0x0B0000)
        for data in (newer, universal(newer)):
            with self.assertRaisesRegex(ValueError, "library.*11.0"):
                matrix.Deployment("10.13").add("library", data)


class MatrixFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.info = {
            "version": "0.3.0",
            "base_commits": {"studio": "1" * 40, "core": "2" * 40, "kit": "3" * 40},
            "qt_sdk_image": "sha256:" + "4" * 64,
            "source_changes": {"studio": "", "core": "", "kit": ""},
            "release_qualified": True,
            "longreach": {"commit": "5" * 40},
            "build_host": {
                "system": "Darwin",
                "model": "Mac-example",
                "macos": "13.6",
                "architecture": "x86_64",
                "virtualized": False,
                "recipe": "native",
                "host_sdk": "13.3",
                "xcode": "Xcode 14.3",
            },
        }

    def package(self, target, info=None):
        base = {
            "linux-amd64": "opt/retrolarium-studio/",
            "macos-amd64": "Retrolarium Studio.app/Contents/Resources/",
        }.get(target, "RetrolariumStudio/")
        host, suffix = matrix.TARGETS[target]
        payload = f"payloads/{host}/synthetic/assembler"
        toolchain = {
            "components": {
                "synthetic": {
                    "license_file": "licenses/synthetic.txt",
                    "license_size": len(b"synthetic tool license\n"),
                    "license_sha256": matrix.sha(b"synthetic tool license\n"),
                    "hosts": {
                        host: {"files": [{"package_path": payload, "sha256": matrix.sha(b"synthetic assembler")}]}
                    },
                }
            }
        }
        files = {
            base + "BUILD-INFO.json": json.dumps(
                dict(self.info, minimum_os=matrix.BUILD_TARGETS[target]["minimum_os"]) if info is None else info
            ).encode(),
            base + "kit/retrolarium_kit/core/toolchains/manifest.json": json.dumps(toolchain).encode(),
            base + "kit/retrolarium_kit/core/toolchains/" + payload: b"synthetic assembler",
            base + "kit/retrolarium_kit/core/toolchains/licenses/synthetic.txt": b"synthetic tool license\n",
            base + "licenses/synthetic.txt": b"synthetic notice",
            base + "LICENSE.txt": b"synthetic license",
            base + "THIRD-PARTY.txt": b"synthetic attribution",
        }
        if target == "macos-amd64":
            name = base + "library"
            files[name] = thin_macho(0x0A0D00)
            key = base + "BUILD-INFO.json"
            files[key] = json.dumps(
                dict(json.loads(files[key]), mach_o={"minos": "10.13", "slices": 1, "path": name})
            ).encode()
        path = self.root / ("RetrolariumStudio-0.3.0-" + target + suffix)
        write_package(path, target, files)
        if target.startswith("win-"):
            (self.root / ("RetrolariumStudio-0.3.0-" + target + "-setup.exe")).write_bytes(b"synthetic setup")
        return path, files


class PositiveMatrixTests(MatrixFixture):
    def test_windows_setup_uses_profile_specific_files_and_notices(self):
        notices = matrix.longreach_notices(release.STUDIO / "THIRD-PARTY.md")
        self.assertIn(b"licenses/Longreach-CRT-LICENSE.txt", notices)
        self.assertNotIn(b"Microsoft-VC2010", notices)
        self.assertNotIn(b"GCC stack-probe", notices)
        for target in ("win-i386", "win-amd64"):
            arch = matrix.BUILD_TARGETS[target]["worker_arch"]
            for compact in (True, False):
                info = {}
                files = {}
                members = {"$PLUGINSDIR/setup.exe": b"setup"}
                if compact:
                    info = {
                        "target": target,
                        "architecture": arch,
                        "longreach_crt": {"profile": "xp-" + arch, "revision": "a" * 40, "manifest_sha256": "b" * 64},
                    }
                    files["app/licenses/Longreach-CRT-LICENSE.txt"] = matrix.sha(b"MIT")
                else:
                    for name in ("msvcr100.dll", "Retrolarium.Setup.CRT.manifest"):
                        path = "Retrolarium.Setup.CRT/" + name
                        members["$PLUGINSDIR/" + path] = name.encode()
                        files["app/" + path] = matrix.sha(name.encode())
                package = {"info": info, "target": target, "files": files, "base": "app/"}

                def run(cmd, **kwargs):
                    self.assertIn("-tnsis", cmd)
                    listing = "".join("Path = " + n + "\n" for n in members)
                    return mock.Mock(stdout=listing if cmd[1] == "l" else members[cmd[-1]])

                with mock.patch.object(matrix.subprocess, "run", side_effect=run):
                    self.assertEqual(matrix.read_setup_worker(Path("setup.exe"), package, "7z"), b"setup")

    def test_reads_all_four_package_formats_without_execution(self):
        for target in matrix.TARGETS:
            with self.subTest(target=target):
                path, files = self.package(target)
                actual = matrix.inspect_package(path, target)
                self.assertEqual(actual["files"], {name: matrix.sha(data) for name, data in files.items()})

    def test_sdk_image_matches_pinned_identity_and_optional_revision(self):
        image = self.info["qt_sdk_image"]
        revision = self.info["longreach"]["commit"]
        for labels in (None, {}, {"org.opencontainers.image.revision": revision}):
            output = json.dumps([{"Id": image, "Config": {"Labels": labels}}])
            with mock.patch.object(matrix.subprocess, "check_output", return_value=output):
                matrix.check_sdk_image(image, revision)

    def test_host_version_range_includes_both_endpoints(self):
        host = self.info["build_host"]
        review = dict(host, macos_min="13.9", macos_max="13.10.2")
        del review["macos"]
        for version in ("13.9.0", "13.10", "13.10.2"):
            matrix.verify_mac_host(review, dict(host, macos=version))

    def test_release_source_links_and_static_notices(self):
        from package_sources import source_index

        licenses = release.STUDIO / "resources/licenses"
        for font in ("Barlow", "IBMPlex"):
            self.assertIn("SIL OPEN FONT LICENSE", (licenses / f"OFL-{font}.txt").read_text(encoding="utf-8").upper())
        qt = release.qt_notices()
        self.assertTrue(
            {"libdbus-1-headers", "wayland-protocol", "wayland-xdg-shell-protocol"}
            <= {item["id"] for item in qt["components"]}
        )
        revisions = dict.fromkeys(matrix.TARGETS, "5" * 40)
        text = source_index(self.info["base_commits"], revisions)
        self.assertIn("/packaging/reviews/relink.md", text)
        for target in ("win-i386", "win-amd64"):
            revision = matrix.BUILD_TARGETS[target]["longreach_crt"]["revision"]
            self.assertIn(f"Longreach CRT repository and commit for {target} at {revision}", text)
            self.assertIn(
                f"/longreach-qt/blob/{revisions[target]}/scripts/build/qt5-windows-xp/h5/crt-source.json", text
            )
        self.assertNotIn("[xwin]", text)
        self.assertIn("[mingw13]", text)
        x11 = json.loads((licenses / "linux-x11/manifest.json").read_text(encoding="utf-8"))
        python = json.loads((licenses / "posix-python/manifest.json").read_text(encoding="utf-8"))
        for component in x11["components"]:
            self.assertIn(component["url"], text)
            self.assertIn(component["archive_sha256"], text)
        for download in python["downloads"].values():
            self.assertIn(download["url"], text)
            self.assertIn(download["sha256"], text)
        for folder, entries in (
            ("linux-x11", x11["components"]),
            ("posix-python", python["notices"]),
            ("qt-3rdparty", qt["components"]),
        ):
            for item in entries:
                with self.subTest(notice=item["notice"]):
                    self.assertEqual(release.digest(licenses / folder / item["notice"]), item["sha256"])

    def test_source_index_lists_distinct_target_revisions(self):
        from package_sources import source_index

        revisions = dict.fromkeys(matrix.TARGETS, "5" * 40)
        revisions["linux-amd64"] = "6" * 40
        text = source_index(self.info["base_commits"], revisions)
        for target, rev in revisions.items():
            self.assertIn(f"Longreach Qt for {target} at {rev}", text)

    def test_qualified_matrix_notes_cover_six_actual_assets(self):
        from shutil import copyfile

        profiles = {key: dict(value) for key, value in matrix.BUILD_TARGETS.items()}
        license_text = b"synthetic CRT license"
        for target, profile in profiles.items():
            path, files = self.package(target)
            if target.startswith("win-"):
                base = "RetrolariumStudio/"
                profile["crt_license_sha256"] = matrix.sha(license_text)
                info = json.loads(files[base + "BUILD-INFO.json"])
                info.update(
                    target=target,
                    architecture=profile["worker_arch"],
                    qt_sdk_image=profile["sdk_image"],
                    longreach_crt=profile["longreach_crt"],
                )
                files[base + "BUILD-INFO.json"] = json.dumps(info).encode()
                files[base + "THIRD-PARTY.txt"] = matrix.longreach_notices(release.STUDIO / "THIRD-PARTY.md")
                files[base + "licenses/Longreach-CRT-LICENSE.txt"] = license_text
            else:
                files[next(n for n in files if n.endswith("/THIRD-PARTY.txt"))] = (
                    release.STUDIO / "THIRD-PARTY.md"
                ).read_bytes()
            write_package(path, target, files)
        matrix.prepare(self.root, "0.3.0")
        studio = self.root / "checkout"
        (studio / "resources/licenses").mkdir(parents=True)
        (studio / "resources/licenses/synthetic.txt").write_bytes(b"synthetic notice")
        (studio / "LICENSE").write_bytes(b"synthetic license")
        copyfile(release.STUDIO / "THIRD-PARTY.md", studio / "THIRD-PARTY.md")
        (studio / "CHANGELOG.md").write_text("## 0.3.0\n\nSynthetic release.\n")
        (studio / "CMakeLists.txt").write_text("project(retrolarium VERSION 0.3.0)")
        evidence = studio / "packaging/reviews/synthetic.md"
        evidence.parent.mkdir(parents=True)
        evidence.write_bytes(b"synthetic review")
        review = {
            "status": "reviewed",
            "longreach_commit": self.info["longreach"]["commit"],
            "build_host": self.info["build_host"],
            "sdk_image": self.info["qt_sdk_image"],
            "evidence": [{"path": "packaging/reviews/synthetic.md", "sha256": matrix.sha(evidence.read_bytes())}],
        }
        (studio / "packaging/release-qualification.json").write_text(
            json.dumps(
                {
                    "schema": "retrolarium.release-qualification",
                    "schema_version": 1,
                    "targets": {
                        target: {**review, **profiles[target]} if target.startswith("win-") else review
                        for target in matrix.TARGETS
                    },
                }
            )
        )
        sources = {"Studio": {"commit": "1" * 40, "changes": None}, "Core": {"commit": "2" * 40, "changes": None}}
        with (
            mock.patch.object(release, "STUDIO", studio),
            mock.patch.object(matrix, "BUILD_TARGETS", profiles),
            mock.patch.object(release, "verify_core_ref"),
            mock.patch.object(release, "verify_kit_ref", return_value="3" * 40),
            mock.patch.object(release, "sources", return_value=sources),
            mock.patch.object(release, "git", return_value=b""),
            mock.patch.object(matrix, "verify_runtime_contract"),
            mock.patch.object(matrix, "verify_windows_installer") as installer,
        ):
            matrix.public_build_qualification(
                "win-amd64",
                profiles["win-amd64"]["sdk_image"],
                {name: {"status": "", "commit": commit} for name, commit in self.info["base_commits"].items()},
                self.info["longreach"],
                crt=profiles["win-amd64"]["longreach_crt"],
            )
            matrix.notes(self.root)
        self.assertEqual(installer.call_count, 2)
        source_index = (self.root / "SOURCES.md").read_text(encoding="utf-8")
        for rev in ("1", "2", "3", "5"):
            self.assertIn(rev * 40, source_index)
        self.assertIn("MAME", source_index)
        self.assertEqual(len((self.root / "SHA256SUMS.txt").read_text().splitlines()), 6)
        for profile in matrix.BUILD_TARGETS.values():
            self.assertIn(profile["minimum_os"], (self.root / "release-notes.md").read_text())


class PublicationRefusalTests(MatrixFixture):
    # Do not run these rejection/guard cases locally; ordinary CI discovers them.
    def test_windows_review_needs_the_exact_crt_receipt(self):
        for target in ("win-i386", "win-amd64"):
            profile = matrix.BUILD_TARGETS[target]
            crt = profile["longreach_crt"]
            for changed in (None, dict(crt, revision="1" * 40), dict(crt, manifest_sha256="2" * 64)):
                with self.assertRaisesRegex(ValueError, "CRT receipt"):
                    matrix.verify_windows_sdk(target, profile["sdk_image"], changed)

    def test_sdk_label_must_match_the_selected_recipe(self):
        image = self.info["qt_sdk_image"]
        for value in ("", "9" * 40):
            labels = {"org.opencontainers.image.revision": value}
            output = json.dumps([{"Id": image, "Config": {"Labels": labels}}])
            with (
                mock.patch.object(matrix.subprocess, "check_output", return_value=output),
                self.assertRaisesRegex(ValueError, "Longreach revision"),
            ):
                matrix.check_sdk_image(image, self.info["longreach"]["commit"])

    def test_package_must_match_reviewed_sdk_revision(self):
        for target in matrix.TARGETS:
            for value in (None, {"commit": "9" * 40}):
                with (
                    self.subTest(target=target, longreach=value),
                    mock.patch.object(matrix, "check_sdk_review", return_value={"longreach_commit": "5" * 40}),
                    self.assertRaisesRegex(ValueError, "Longreach revision"),
                ):
                    matrix.verify_review(target, {"info": dict(self.info, longreach=value)})

    def test_mac_requires_recipe_specific_inputs(self):
        native = self.info["build_host"]
        docker = dict(native, recipe="docker", docker_server="linux/x86_64")
        for review, actual in (
            (docker, native),
            (docker, dict(docker, docker_server=None)),
            (docker, dict(docker, docker_server="linux/arm64")),
            (native, dict(native, xcode="")),
            (native, dict(native, host_sdk=None)),
            (native, dict(native, recipe="docker")),
            (native, dict(native, macos="13.6.1")),
            (dict(native, recipe="other"), dict(native, recipe="other")),
        ):
            with self.subTest(actual=actual), self.assertRaisesRegex(ValueError, "build host"):
                matrix.verify_mac_host(review, actual)
        review = dict(native, macos_min="13.9", macos_max="13.10.2")
        del review["macos"]
        for version in ("13.8.9", "13.10.3"):
            with self.assertRaisesRegex(ValueError, "build host"):
                matrix.verify_mac_host(review, dict(native, macos=version))
        del review["macos_min"]
        with self.assertRaisesRegex(ValueError, "build host"):
            matrix.verify_mac_host(review, native)

    def test_mac_requires_matching_reviewed_host(self):
        host = self.info["build_host"]
        review = {"longreach_commit": "5" * 40, "build_host": host}
        for actual in (None, dict(host, model="VMware7,1"), dict(host, virtualized=True), dict(host, host_sdk="14")):
            with (
                self.subTest(actual=actual),
                mock.patch.object(matrix, "check_sdk_review", return_value=review),
                self.assertRaisesRegex(ValueError, "build host"),
            ):
                matrix.verify_review("macos-amd64", {"info": dict(self.info, build_host=actual)})
        with self.assertRaisesRegex(ValueError, "build host"):
            matrix.verify_mac_host(None, host)

    def test_public_producer_cannot_qualify_an_unreviewed_sdk(self):
        sources = {name: {"status": "", "commit": value} for name, value in self.info["base_commits"].items()}
        with self.assertRaisesRegex(ValueError, "review is pending"):
            matrix.public_build_qualification("win-amd64", self.info["qt_sdk_image"], sources)

    def test_public_producer_cannot_qualify_dirty_sources(self):
        sources = {name: {"status": "", "commit": value} for name, value in self.info["base_commits"].items()}
        sources["studio"]["status"] = "M synthetic.cpp"
        with self.assertRaisesRegex(ValueError, "clean Studio"):
            matrix.public_build_qualification("win-amd64", self.info["qt_sdk_image"], sources)

    def test_both_acceptance_marker_names_refuse_publication(self):
        for key in ["release_qualified", "public_release_qualified"]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "not qualified"):
                release.require_release_qualified({key: False})

    def test_marker_types_and_pending_review_cannot_approve_a_package(self):
        for info in [{"release_qualified": "true"}, {"local_only": True}, {"qualification_pending": ["SDK"]}]:
            with self.subTest(info=info), self.assertRaises(ValueError):
                release.require_release_qualified(info)

    def test_release_zip_refuses_local_package_before_writing(self):
        folder = self.root / "package"
        folder.mkdir()
        (folder / "BUILD-INFO.json").write_text('{"release_qualified":false}')
        with self.assertRaisesRegex(ValueError, "not qualified"):
            release.write_zip(folder, self.root / "release.zip")
        self.assertFalse((self.root / "release.zip").exists())

    def test_archive_qualification_refuses_marker_before_legacy_notices(self):
        path, _ = self.package("win-amd64", {"release_qualified": False})
        with zipfile.ZipFile(path) as archive, self.assertRaisesRegex(ValueError, "not qualified"):
            release.verify_archive_qualification(archive, "RetrolariumStudio/")

    def test_package_marker_does_not_replace_repository_sdk_review(self):
        path, _ = self.package("win-amd64")
        package = matrix.inspect_package(path, "win-amd64")
        with self.assertRaisesRegex(ValueError, "review is pending"):
            matrix.verify_review("win-amd64", package)

    def test_changed_kit_payload_is_not_an_inventory(self):
        path, files = self.package("win-amd64")
        name = next(name for name in files if "/payloads/" in name)
        files[name] = b"changed synthetic assembler"
        write_package(path, "win-amd64", files)
        with self.assertRaisesRegex(ValueError, "payload differs"):
            matrix.inspect_package(path, "win-amd64")

    def test_path_escape_is_rejected_in_each_container(self):
        for target in matrix.TARGETS:
            path, files = self.package(target)
            files["../outside"] = b"synthetic"
            write_package(path, target, files)
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "invalid package member"):
                matrix.inspect_package(path, target)


if __name__ == "__main__":
    unittest.main()
