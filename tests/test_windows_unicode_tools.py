"""Run with Studio's installed python/python.exe. No game inputs are needed."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class WindowsUnicodeToolsTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows package")
    def test_interpreter_integer_formats(self):
        app = Path(sys.executable).resolve().parents[1]
        if not (app / "kit/rltool.py").is_file():
            self.skipTest("Run with the packaged interpreter")
        import ctypes as c

        signed = c.c_ssize_t(2 - sys.maxsize)
        unsigned = c.c_size_t(2 * sys.maxsize - 1)
        large = c.c_longlong((1 << 60) + 123)
        expected = f"{signed.value} {unsigned.value}"
        unicode_format = c.pythonapi["PyUnicode_FromFormat"]
        byte_format = c.pythonapi["PyBytes_FromFormat"]
        for formatter in (unicode_format, byte_format):
            formatter.argtypes = [c.c_char_p]
            formatter.restype = c.py_object
        self.assertEqual(byte_format(b"%zd %zu", signed, unsigned), expected.encode("ascii"))
        self.assertEqual(
            unicode_format(b"%zd %zu %td %jd %lld", signed, unsigned, signed, large, large),
            f"{expected} {signed.value} {large.value} {large.value}",
        )
        error = UnicodeEncodeError("ascii", "abcde", 1, 4, "test")
        self.assertIn("position 1-3", str(error))
        snprintf = c.pythonapi["PyOS_snprintf"]
        snprintf.argtypes = [c.c_char_p, c.c_size_t, c.c_char_p]
        buffer = c.create_string_buffer(64)
        self.assertEqual(snprintf(buffer, len(buffer), b"%zd %zu", signed, unsigned), len(expected))
        self.assertEqual(buffer.value, expected.encode("ascii"))

    @unittest.skipUnless(os.name == "nt", "Windows package")
    def test_project_file_sync_and_pipe(self):
        app = Path(sys.executable).resolve().parents[1]
        if not (app / "kit/rltool.py").is_file():
            self.skipTest("Run with the packaged interpreter")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "Проект.bin"
            with path.open("wb") as stream:
                stream.write(b"project")
                stream.flush()
                os.fsync(stream.fileno())
            self.assertEqual(path.read_bytes(), b"project")
        reader, writer = os.pipe()
        try:
            self.assertEqual(os.write(writer, b"ok"), 2)
            self.assertEqual(os.read(reader, 2), b"ok")
        finally:
            os.close(writer)
            os.close(reader)

    @unittest.skipUnless(os.name == "nt", "Windows package")
    def test_interpreter_startup_and_thread(self):
        app = Path(sys.executable).resolve().parents[1]
        if not (app / "kit/rltool.py").is_file():
            self.skipTest("Run with the packaged interpreter")
        # A PE import check cannot detect mismatched CPython interpreter
        # layouts or Python methods missing from an otherwise valid _ssl.pyd.
        program = """
import ssl
from concurrent.futures import ThreadPoolExecutor

def worker():
    return (all(value for value in (1, 2)), callable(ssl.enum_certificates), callable(ssl.enum_crls))

with ThreadPoolExecutor(max_workers=1) as pool:
    print(pool.submit(worker).result())
"""
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", program], check=True, stdout=subprocess.PIPE, timeout=30
        )
        self.assertEqual(result.stdout.strip(), b"(True, True, True)")

    @unittest.skipUnless(os.name == "nt", "Windows package")
    def test_locale_survives_message_lookup_by_name(self):
        app = Path(sys.executable).resolve().parents[1]
        if not (app / "kit/rltool.py").is_file():
            self.skipTest("Run with the packaged interpreter")
        host = "windows-x86" if sys.maxsize < 2**32 else "windows-x86_64"
        tools = app / "kit/retrolarium_kit/core/toolchains/payloads" / host
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            messages = project / "Файлы сообщений"
            messages.mkdir()
            for catalog in (tools / "asl").glob("*.msg"):
                shutil.copy2(catalog, messages)
            env = dict(os.environ, LANG="ru_RU.UTF-8", AS_MSGPATH=str(messages), PATH=str(tools / "asl"))
            for key in ("LC_MESSAGES", "LC_ALL"):
                env.pop(key, None)
            # Windows resolves the executable before applying the child PATH.
            # Resolve it explicitly and leave argv[0] bare to require AS_MSGPATH.
            exe = shutil.which("asl.exe", path=env["PATH"])
            self.assertIsNotNone(exe)
            (project / "main.asm").write_text("    cpu Z80\n    org 0\n    db 1,2,3\n", encoding="ascii")
            result = subprocess.run(
                ["asl.exe", "-q", "-n", "-o", "main.p", "main.asm"],
                executable=exe,
                env=env,
                cwd=project,
                check=True,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(result.stderr, b"")
            self.assertEqual(result.stdout.strip(), b"")
            subprocess.run([tools / "p2bin/p2bin.exe", "main.p", "out.bin"], cwd=project, check=True, timeout=30)
            self.assertEqual((project / "out.bin").read_bytes(), bytes([1, 2, 3]))

    @unittest.skipUnless(os.name == "nt", "Windows package")
    def test_relative_includes_from_unicode_working_directory(self):
        app = Path(sys.executable).resolve().parents[1]
        if not (app / "kit/rltool.py").is_file():
            self.skipTest("Run with the packaged interpreter")
        host = "windows-x86" if sys.maxsize < 2**32 else "windows-x86_64"
        tools = app / "kit/retrolarium_kit/core/toolchains/payloads" / host
        with tempfile.TemporaryDirectory() as temporary:
            for folder in ("with spaces", "Мой проект", "日本語", "Иван/project"):
                with self.subTest(folder=folder):
                    project = Path(temporary) / folder
                    for part in ("src", "other", "data", "build"):
                        (project / part).mkdir(parents=True)
                    wrapper = "build/retrolarium-main.68k"
                    (project / wrapper).write_text(
                        '    cpu 68000\n    include "src/main.asm"\n    end\n', encoding="ascii"
                    )
                    (project / "src/main.asm").write_text(
                        '    org 0\n    dc.b 1,2\n    include "other/extra.asm"\n    binclude "data/test.bin"\n',
                        encoding="ascii",
                    )
                    (project / "other/extra.asm").write_text("    dc.b 3,4\n", encoding="ascii")
                    (project / "data/test.bin").write_bytes(bytes([5, 6, 7, 8]))
                    obj = "build/main.p"
                    binary = "build/result.bin"
                    flags = ["-xx", "-n", "-q", "-A", "-L", "-U", "-i", ".", "-o", obj]
                    subprocess.run([tools / "asl/asl.exe", *flags, wrapper], cwd=project, check=True, timeout=30)
                    subprocess.run(
                        [tools / "p2bin/p2bin.exe", obj, binary, "-p=FF"], cwd=project, check=True, timeout=30
                    )
                    self.assertEqual((project / binary).read_bytes(), bytes(range(1, 9)))

    @unittest.skipUnless(os.name == "nt", "Windows package")
    def test_assemble_in_unicode_directory(self):
        app = Path(sys.executable).resolve().parents[1]
        if not (app / "kit/rltool.py").is_file():
            self.skipTest("Run with the packaged interpreter")
        host = "windows-x86" if sys.maxsize < 2**32 else "windows-x86_64"
        tools = app / "kit/retrolarium_kit/core/toolchains/payloads" / host
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "Мой тест Café 日本語"
            for name in ("asl", "p2bin"):
                shutil.copytree(tools / name, root / name)
            source = root / "пример.asm"
            obj = root / "résultat.p"
            binary = root / "結果.bin"
            source.write_text("    cpu Z80\n    org 0\n    db 1,2,3\n", encoding="ascii")
            subprocess.run([root / "asl/asl.exe", "-o", obj, source], cwd=root, check=True, timeout=30)
            subprocess.run([root / "p2bin/p2bin.exe", obj, binary], cwd=root, check=True, timeout=30)
            self.assertEqual(binary.read_bytes(), bytes([1, 2, 3]))


if __name__ == "__main__":
    unittest.main()
