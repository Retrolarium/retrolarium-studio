"""Local build orchestration checks with synthetic SDK receipts and import lists."""

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch


class LongreachTests(unittest.TestCase):
    def setUp(self):
        tools = Path(__file__).resolve().parents[1] / "tools"
        with (
            patch.object(sys, "path", [str(tools / "windows"), str(tools / "build"), *sys.path]),
            patch.dict(sys.modules),
        ):
            import longreach
            import win_longreach
            import longreach_extensions
            import package

            self.package = package
            import installer

            self.installer = installer
            import longreach_yy

            self.yy = longreach_yy
            import longreach_link

            self.ext = longreach_extensions

            self.link = longreach_link

            self.worker = longreach
            self.host = win_longreach

    def test_fresh_assembler_checkout_materializes_the_pinned_head(self):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "tools/windows"), *sys.path]):
            import toolchains
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            commands = []

            def run(*command, **kwargs):
                commands.append(command)
                if command[1] == "clone":
                    (root / "cc65").mkdir()
                if command[1] == "checkout":
                    (root / "cc65" / "Makefile").write_text("all:", encoding="utf-8")

            with (
                patch.object(toolchains, "run", side_effect=run),
                patch.object(toolchains.subprocess, "check_output", return_value=""),
            ):
                folder, status = toolchains.checkout("cc65", root)
            self.assertTrue((folder / "Makefile").exists())
            self.assertEqual(commands[1], ("git", "checkout", "--detach", toolchains.REVISIONS["cc65"]))
            self.assertEqual(status, "")

    def test_kit_uses_only_rebuilt_host(self):
        self.assertEqual(self.host.stages(["kit", "assemblers"]), ["assemblers", "kit"])
        host = "windows-x86"
        exe = {"package_path": "payloads/windows-x86/asl/asl.exe"}
        hosts = {host: {"files": [exe, {"package_path": "payloads/windows-x86/asl/MSVCR100.dll"}]}, "linux": {}}
        component = {"hosts": hosts}
        manifest = {"distribution": {host: {}, "linux": {}}, "components": {"asl": component}}
        self.package.select_host(manifest, host)
        self.assertEqual(manifest["distribution"], {host: {}})
        self.assertEqual(component["hosts"], {host: {"files": [exe]}})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            tools = out / "toolchains"
            (tools / "asl").mkdir(parents=True)
            (tools / "manifest.json").write_text(json.dumps(manifest))
            (tools / "build.json").write_text(json.dumps({"files": {"asl/asl.exe": "outdated"}}))
            (tools / "asl/asl.exe").write_bytes(b"rebuilt")
            with self.assertRaisesRegex(ValueError, "build receipt"):
                self.package.stage_toolchains("x86", "image", out, out, tools, longreach_crt=True)

    def test_package_stages_each_component_once(self):
        expected = [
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
        ]
        self.assertEqual(self.host.stages(["package", "nsis", "python-runtime", "mame"]), expected)
        with self.assertRaisesRegex(ValueError, "coordinated Longreach CRT"):
            self.package.stage("x86", {"release_qualified": True}, longreach_crt=True)

    def test_coordinated_maps_stay_in_scratch(self):
        def copy(command, source, target):
            self.assertEqual(command, "cp")
            target.write_bytes(source.encode())

        with tempfile.TemporaryDirectory() as tmp, patch.object(self.host, "run", side_effect=copy):
            work = Path(tmp)
            maps = self.host.export_maps("worker", work)
            self.assertEqual(len(maps), 5)
            for name, digest in maps.items():
                target = work / "maps" / name
                self.assertEqual(target.read_bytes(), ("worker:/out/" + name).encode())
                self.assertEqual(self.host.sha(target), digest)

    def test_coordinated_windows_delivery_uses_reviewed_pins(self):
        from types import SimpleNamespace

        tools = Path(__file__).resolve().parents[1] / "tools"
        with patch.object(sys, "path", [str(tools), *sys.path]):
            import release_matrix as matrix

        commits = dict.fromkeys(("studio", "kit", "core"), "c" * 40)
        for arch, target in (("x86", "win-i386"), ("x64", "win-amd64")):
            profile = matrix.BUILD_TARGETS[target]
            review = dict(matrix.sdk_record(target), status="reviewed")
            qt = {"commit": review["longreach_commit"], "status": ""}
            crt_source = {"revision": profile["longreach_crt"]["revision"], "repository": "https://example.org/crt.git"}

            def identity(root):
                return qt if root.name == "qt" else {"commit": "c" * 40, "status": ""}

            def build(request, snapshots, *, coordinated_build, public):
                self.assertEqual(snapshots, commits)
                self.assertTrue(coordinated_build and public)
                self.assertEqual(request.image, profile["sdk_image"])
                self.assertEqual(request.crt_revision, profile["longreach_crt"]["revision"])
                self.assertEqual(request.stage[-1], "package")
                folder = request.delivery / "delivery"
                folder.mkdir(parents=True)
                files = {"SHA256SUMS.txt": "ignored"}
                for suffix in (".zip", "-setup.exe"):
                    path = folder / ("RetrolariumStudio-0.3.0-" + target + suffix)
                    path.write_bytes(b"synthetic")
                    files[path.name] = self.host.sha(path)
                record = {
                    "sdk": dict(profile["longreach_crt"], **crt_source),
                    "artifacts": {"files": files, "release_qualified": public},
                }
                request.out.write_text(json.dumps({"stages": {"package": record}}), encoding="utf-8")

            with (
                tempfile.TemporaryDirectory() as tmp,
                patch.object(self.host, "snapshots", return_value=commits),
                patch.object(self.host, "git", return_value=json.dumps(crt_source).encode()) as read_record,
                patch.object(self.host, "identity", side_effect=identity),
                patch.object(matrix, "sdk_record", return_value=review),
                patch.object(matrix, "check_sdk_image") as inspect,
                patch.object(self.host, "build", side_effect=build),
            ):
                root = Path(tmp)
                delivery = root / "final"
                delivery.mkdir()
                args = SimpleNamespace(
                    qt_kit=root / "qt",
                    out=root,
                    longreach_inputs=root / "inputs",
                    public_release=True,
                    version="0.3.0",
                    jobs=2,
                )
                self.assertEqual(self.host.coordinated(args, arch, delivery), 0)
                read_record.assert_called_once_with(
                    args.qt_kit, "show", qt["commit"] + ":scripts/build/qt5-windows-xp/h5/crt-source.json"
                )
                inspect.assert_called_once_with(
                    profile["sdk_image"], qt["commit"], profile["longreach_crt"]["revision"]
                )
                self.assertEqual(len(list(delivery.iterdir())), 2)

    def test_package_exports_driver_separately_and_checks_hashes(self):
        def fake_copy(command, source, target):
            self.assertEqual(command, "cp")
            target.write_bytes(b"test")

        with tempfile.TemporaryDirectory() as tmp, patch.object(self.host, "run", side_effect=fake_copy):
            root = Path(tmp)
            data = root / "sample"
            data.write_bytes(b"test")
            digest = self.host.sha(data)
            artifacts = {
                "files": {"portable.zip": digest},
                "gui_driver": {"path": "native/driver.exe", "sha256": digest},
            }
            self.host.export_package("container", root / "output", artifacts)
            self.assertEqual([p.name for p in (root / "output/delivery").iterdir()], ["portable.zip"])
            self.assertTrue((root / "output/testing/retrolarium-gui-regression.exe").is_file())
            artifacts["files"]["portable.zip"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                self.host.export_package("container", root / "other", artifacts)

    def test_xp_system_imports(self):
        self.worker.check_xp_imports({"shell32.dll": ["#232"], "msvcrt.dll": ["_wputenv"]})
        for name in ("_wputenv_s", "wcscat_s", "wcscpy_s", "wcsncpy_s", "wcstok_s"):
            with self.assertRaisesRegex(ValueError, name):
                self.worker.check_xp_imports({"msvcrt.dll": [name]})
        with self.assertRaisesRegex(ValueError, "SHSetFolderPathW"):
            self.worker.check_xp_imports({"shell32.dll": ["SHSetFolderPathW"]})

    def test_console_runtime_imports(self):
        self.assertEqual(self.host.stages(["mame", "yy"]), ["prerequisites", "yy", "mame"])
        for entry in (
            {"imports": {"bcrypt.dll": []}, "additional_imports": []},
            {"imports": {}, "additional_imports": ["bcrypt.dll"]},
        ):
            with patch.object(self.worker, "check_executable", return_value=entry):
                with self.assertRaisesRegex(ValueError, "XP MAME"):
                    self.worker.verify_mame("x86", Path("out"))

    def test_link_orders_prerequisites_and_core_once(self):
        self.assertEqual(
            self.host.stages(["python-link", "prerequisites", "python-objects"]),
            ["prerequisites", "python-objects", "python-link"],
        )
        self.assertEqual(self.host.stages(["python-link"]), ["prerequisites", "python-objects", "python-link"])
        self.assertEqual(self.host.stages(["native"]), ["native"])

    def test_runtime_requires_extensions_and_actual_yy(self):
        self.assertEqual(
            self.host.stages(["python-runtime", "yy", "python-extensions"]),
            [
                "dependencies",
                "prerequisites",
                "python-objects",
                "python-link",
                "python-extensions",
                "yy",
                "python-runtime",
            ],
        )
        files = {"_socket.pyd": {"imports": {"retrolarium_yy.dll": ["Foo@4"], "python314.dll": ["Py_BuildValue"]}}}
        exports = {"retrolarium_yy.dll": {"Foo@4"}, "python314.dll": {"Py_BuildValue"}}
        self.assertEqual(self.worker.check_runtime_links(files, exports), ["Foo@4"])
        exports["retrolarium_yy.dll"] = {"Foo"}
        with self.assertRaisesRegex(ValueError, "Foo@4"):
            self.worker.check_runtime_links(files, exports)
        with self.assertRaisesRegex(ValueError, "No YY imports"):
            self.worker.check_runtime_links({}, exports)

    def test_extension_dependencies(self):
        self.assertEqual(
            self.host.stages(["python-extensions", "dependencies", "python-link"]),
            ["dependencies", "prerequisites", "python-objects", "python-link", "python-extensions"],
        )
        modules = set(self.ext.STANDARD_EXTENSIONS) | {"_lzma", "_ctypes", "_sqlite3", "_ssl", "_hashlib"}
        self.assertEqual(len(modules), 20)
        self.assertNotIn("_tkinter", modules)

    def test_extension_contract(self):
        imports = {"python314.dll": [], "sqlite3.dll": [], "retrolarium_yy.dll": ["Foo"]}
        exports = {"PyInit__sqlite3"}
        self.ext.validate("_sqlite3", imports, exports, {"Foo"})
        with self.assertRaisesRegex(ValueError, "YY import"):
            self.ext.validate("_sqlite3", imports, exports, set())
        with self.assertRaisesRegex(ValueError, "entry point"):
            self.ext.validate("_sqlite3", imports, {"PyInit_wrong"}, {"Foo"})
        del imports["sqlite3.dll"]
        with self.assertRaisesRegex(ValueError, "SQLite import"):
            self.ext.validate("_sqlite3", imports, exports, {"Foo"})
        with self.assertRaisesRegex(ValueError, "SQLite entry"):
            self.ext.validate("sqlite3", {}, set(), set())

    def test_yy_only_build_and_startup(self):
        self.assertEqual(self.host.stages(["yy"]), ["yy"])
        tables = ["AAA0", "AAA1", "AAB0", "AAC0"]
        mapping = "00100 0000 0 MyEntry@12\n" + "".join(f"yy.o:(.YYThr${name})\n" for name in tables)
        headers = "AddressOfEntryPoint: 0x100"
        self.assertEqual(self.yy.validate_startup("MyEntry@12", mapping, headers), tables)
        with self.assertRaisesRegex(ValueError, "entry point"):
            self.yy.validate_startup("MyEntry@12", mapping, headers + "0")
        with self.assertRaisesRegex(ValueError, "initializer order"):
            self.yy.validate_startup("MyEntry@12", mapping.replace("AAA1", "AAC1"), headers)

    def test_import_contract_matches_both_yy_profiles(self):
        x86 = self.link.yy_contract("x86")[1]
        x64 = self.link.yy_contract("x64")[1]
        self.assertEqual((len(x86), len(x64)), (677, 227))
        self.assertIn("SetFileInformationByHandle@16", x86)
        self.assertNotIn("SetFileInformationByHandle", x64)
        self.assertIn("CopyFile2@12", x86)
        self.assertIn("CopyFile2", x64)

    def test_dll_and_exe_select_one_startup_and_keep_runtime_order(self):
        linker = self.link.Linker("x86", Path("obj"))
        with (
            patch.object(self.link, "run") as run,
            patch.object(Path, "read_text", return_value="lib/longreach-consumer.lib\n"),
        ):
            linker.link(Path("core.dll"), ["core.o"])
            args = [str(a).replace(chr(92), "/") for a in run.call_args.args]
            self.assertIn("obj/crtdll.o", args)
            self.assertNotIn("obj/ucrtexe.o", args)
            self.assertLess(args.index("obj/yy.a"), args.index("-lkernel32"))
            self.assertLess(args.index("/opt/h5/lib/longreach-consumer.lib"), args.index("-lmingwex"))
            linker.link(Path("pythonw.exe"), ["pythonw.o"], wide=True, gui=True, use_yy=False)
            args = [str(a).replace(chr(92), "/") for a in run.call_args.args]
            self.assertIn("obj/ucrtexe.o", args)
            self.assertIn("obj/crt0_w.o", args)
            self.assertNotIn("obj/crtdll.o", args)
            self.assertNotIn("obj/yy.a", args)

    def test_pins_are_read_from_selected_studio_commit(self):
        commits = ["a" * 40, "b" * 40, "c" * 40]
        with patch.object(self.host, "git", side_effect=[s.encode() for s in commits]) as git:
            self.assertEqual(self.host.snapshots(), dict(zip(("studio", "core", "kit"), commits)))
            self.assertEqual(git.call_args_list[1].args[-1], commits[0] + ":.github/core-ref")
            self.assertEqual(git.call_args_list[2].args[-1], commits[0] + ":.github/kit-ref")

    def test_compact_sdk_checks_profile_and_library_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdk = Path(tmp) / "h5"
            sdk.mkdir()
            descriptor = sdk / "libraries.json"
            descriptor.write_text(json.dumps({"variant": "compact", "target": "i686-w64-windows-gnu"}))
            receipt = {"profile": "xp-x86", "manifest_sha256": self.worker.sha256(descriptor)}
            (sdk / "source.json").write_text(json.dumps(receipt))
            (sdk.parent / "h5-profile").write_text("xp-x86")
            with patch.object(self.worker, "SDK", sdk):
                self.assertEqual(self.worker.sdk_identity("x86"), receipt)
                with self.assertRaisesRegex(ValueError, "xp-x64"):
                    self.worker.sdk_identity("x64")
                descriptor.write_text("{}")
                with self.assertRaisesRegex(ValueError, "manifest"):
                    self.worker.sdk_identity("x86")

    def test_freestanding_installer_build(self):
        self.assertEqual(self.host.stages(["nsis"]), ["nsis"])
        for arch, cpu in (("x86", "i686"), ("x64", "x86_64")):
            driver = self.installer.stub_driver(arch, False, "/build/load_config.o", "_load_config_used")
            self.assertIn(f"--target={cpu}-w64-windows-gnu", driver)
            self.assertIn("-nostdlib", driver)
            self.assertNotIn("-lmsvcr", driver)
        entry = {"machine": "0x14c", "subsystem_version": [4, 0], "imports": {"kernel32.dll": []}}
        with (
            patch.object(self.worker, "inspect", return_value=entry),
            patch.object(self.worker.subprocess, "check_output", return_value="") as readobj,
        ):
            self.worker.check_executable("stub.exe", "x86", bootstrap=True)
            with self.assertRaisesRegex(ValueError, "runtime"):
                self.worker.check_executable("app.exe", "x86")
            readobj.return_value = "DelayImport {\n  Name: msvcrt.dll\n}\n"
            with self.assertRaisesRegex(ValueError, "bootstrap imports"):
                self.worker.check_executable("stub.exe", "x86", bootstrap=True)

    def test_pe_and_delay_imports(self):
        entry = {"machine": "0x14c", "subsystem_version": [5, 1], "imports": {"msvcrt.dll": []}}
        with (
            patch.object(self.worker, "inspect", return_value=entry),
            patch.object(
                self.worker.subprocess, "check_output", return_value="Import {\n  Name: msvcrt.dll\n}\n"
            ) as readobj,
        ):
            self.assertEqual(self.worker.check_executable("app.exe", "x86")["additional_imports"], [])
            with self.assertRaisesRegex(ValueError, "machine"):
                self.worker.check_executable("app.exe", "x64")
            readobj.return_value += "DelayImport {\n  Name: MSVCR100.dll\n}\n"
            with self.assertRaisesRegex(ValueError, "runtime"):
                self.worker.check_executable("app.exe", "x86")
            entry["subsystem_version"] = [6, 1]
            with self.assertRaisesRegex(ValueError, "Subsystem"):
                self.worker.check_executable("app.exe", "x86")

    def test_delay_thunks_share_the_regular_dll_and_preserve_ordinals(self):
        from types import SimpleNamespace

        def image(bits, legacy):
            data = bytearray(2048)
            data[:2] = b"MZ"
            struct.pack_into("<I", data, 60, 128)
            data[128:132] = b"PE\0\0"
            opt = 152
            pe32 = bits == 32
            struct.pack_into("<HHIIIHH", data, 132, 0x14C if pe32 else 0x8664, 0, 0, 0, 0, 224 if pe32 else 240, 0)
            struct.pack_into("<H", data, opt, 0x10B if pe32 else 0x20B)
            fmt = "<I" if pe32 else "<Q"
            struct.pack_into(fmt, data, opt + (28 if pe32 else 24), 0x400000)
            directories = opt + (96 if pe32 else 112)
            struct.pack_into("<I", data, directories - 4, 16)
            struct.pack_into("<II", data, directories + 8, 512, 40)
            struct.pack_into("<II", data, directories + 13 * 8, 576, 64)
            struct.pack_into("<5I", data, 512, 768, 0, 0, 704, 0)
            struct.pack_into(fmt, data, 768, 864)
            base = 0x400000 if legacy else 0
            struct.pack_into("<8I", data, 576, int(not legacy), base + 704, 0, base + 960, base + 800, 0, 0, 0)
            struct.pack_into(fmt, data, 800, base + 896)
            struct.pack_into(fmt, data, 800 + bits // 8, (1 << (bits - 1)) | 17)
            struct.pack_into("16s", data, 704, b"MSVCRT.dll")
            struct.pack_into("16s", data, 866, b"memcpy")
            struct.pack_into("16s", data, 898, b"wcscpy_s")
            return data

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(self.worker.subprocess, "check_output", return_value=""),
        ):
            path = Path(folder) / "probe.exe"
            for bits, legacy in ((32, False), (32, True), (64, False)):
                path.write_bytes(image(bits, legacy))
                entry = self.worker.inspect(path)
                self.assertEqual(entry["imports"]["msvcrt.dll"], ["memcpy", "wcscpy_s", "#17"])
                if bits == 32:
                    with self.assertRaisesRegex(ValueError, "wcscpy_s"):
                        self.worker.check_executable(path, "x86")
                else:
                    self.worker.check_executable(path, "x64")
                files = {"module": {"imports": {"retrolarium_yy.dll": entry["imports"]["msvcrt.dll"]}}}
                abi = SimpleNamespace(names={"memcpy": 1, "wcscpy_s": 2}, ordinal_only=[])

                def check():
                    self.worker.check_runtime_links(files, {"retrolarium_yy.dll": self.worker.exported_symbols(abi)})

                with self.assertRaisesRegex(ValueError, "#17"):
                    check()
                abi.ordinal_only.append(17)
                check()
                del abi.names["wcscpy_s"]
                with self.assertRaisesRegex(ValueError, "wcscpy_s"):
                    check()

    def test_link_map_requires_longreach_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "studio.map"
            path.write_text("0001 0 0   _lr_stream_view\n0002 0 0   lr_stream_view\n")
            self.assertEqual(self.worker.check_map(path), ["lr_stream_view"])
            path.write_text("0001 0 0   _main\n")
            with self.assertRaisesRegex(ValueError, "No Longreach"):
                self.worker.check_map(path)


if __name__ == "__main__":
    unittest.main()
