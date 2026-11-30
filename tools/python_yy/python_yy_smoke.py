from pathlib import Path
import sys
import os
import json
import hashlib
import subprocess
import struct
import tempfile
import zipfile
import tomllib
import bz2
import lzma
import sqlite3
import socket
import unicodedata
import ctypes

result = {
    "status": "RUNNING",
    "python": sys.version,
    "bits": struct.calcsize("P") * 8,
    "windows": list(sys.getwindowsversion()),
    "checks": {},
    "security_tests_run": False,
}
out = Path(sys.argv[1])


def save():
    out.write_text(json.dumps(result, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


save()
try:
    payload = b"retrolarium-yy"
    assert hashlib.sha256(payload).hexdigest() == "3065c6fc0fbd9fe7ecc6a336bede45a62cdb3b708e4684f5ee25ef75847c67d5"
    result["checks"]["sha256"] = True
    save()
    assert tomllib.loads("answer=42")["answer"] == 42
    result["checks"]["toml"] = True
    save()
    with tempfile.TemporaryDirectory(prefix="python-yy-", dir=out.parent) as folder:
        path = Path(folder) / "unicode-\u043f\u0440\u043e\u0431\u0430.txt"
        path.write_text("hello \u043c\u0438\u0440", encoding="utf-8")
        assert path.read_text(encoding="utf-8") == "hello \u043c\u0438\u0440"
        result["checks"]["unicode_files"] = True
        save()
        archive = Path(folder) / "sample.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("sample.txt", payload)
        with zipfile.ZipFile(archive) as z:
            assert z.read("sample.txt") == payload
        result["checks"]["zip_deflate"] = True
        save()
    assert bz2.decompress(bz2.compress(payload)) == payload
    assert lzma.decompress(lzma.compress(payload)) == payload
    result["checks"]["bz2_lzma"] = True
    save()
    with sqlite3.connect(":memory:") as db:
        assert db.execute("select 6*7").fetchone()[0] == 42
    result["checks"]["sqlite"] = True
    save()
    assert socket.gethostname()
    result["checks"]["socket_import"] = True
    save()
    assert ctypes.WinDLL("kernel32").GetCurrentProcessId() == os.getpid()
    result["checks"]["ctypes_native_call"] = True
    save()
    child = subprocess.run([sys.executable, "-I", "-S", "-c", "print(42)"], capture_output=True, text=True, timeout=20)
    assert child.returncode == 0 and child.stdout.strip() == "42", (child.returncode, child.stderr)
    result["checks"]["subprocess"] = True
    save()
    assert os.getppid() > 0
    result["checks"]["getppid"] = True
    assert unicodedata.normalize("NFC", "e\u0301") == "\u00e9"
    result["checks"]["unicode_normalization"] = True
    result["status"] = "PASS"
except BaseException:
    import traceback

    result["status"] = "FAIL"
    result["error"] = traceback.format_exc()
save()
print(json.dumps(result, ensure_ascii=True), flush=True)
sys.exit(0 if result["status"] == "PASS" else 1)
