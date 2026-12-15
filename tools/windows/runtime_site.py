"""Startup for the isolated Windows interpreter shipped with Studio."""

import ctypes
import os


def restore_wide_paths():
    # The static CRT in python314.dll can initialize its environment from the
    # ANSI code page even when Qt passed a Unicode environment block. Recover
    # paths before Kit, tempfile or a child process reads the lossy values.
    get_variable = ctypes.WinDLL("kernel32").GetEnvironmentVariableW
    get_variable.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    get_variable.restype = ctypes.c_uint32
    buffer = ctypes.create_unicode_buffer(32768)
    paths = {"USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME", "HOMEPATH", "TEMP", "TMP", "TMPDIR", "PATH"}
    for key, value in list(os.environ.items()):
        if key in paths or key.startswith(("RETROLARIUM_", "XDG_")):
            length = get_variable(key, buffer, len(buffer))
            if 0 < length < len(buffer) and value != buffer.value:
                os.environ[key] = buffer.value


restore_wide_paths()
os.environ.setdefault("SSL_CERT_FILE", os.path.join(os.path.dirname(__file__), "cacert.pem"))
