import os
from pathlib import Path
import difflib

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
src = root / "Python-3.14.6"
p = src / "Modules/posixmodule.c"
backup = root / "posixmodule.c.original"
if not backup.exists():
    backup.write_bytes(p.read_bytes())
text = backup.read_text()
old = """    error = PssCaptureSnapshot(process, PSS_CAPTURE_NONE, 0, &snapshot);"""
new = """    // Resolve the optional Windows 8.1 snapshot fallback at runtime.
    // The existing NtQueryInformationProcess fast path works on older systems.
    typedef DWORD (WINAPI *capture_t)(HANDLE, PSS_CAPTURE_FLAGS, DWORD, HPSS *);
    typedef DWORD (WINAPI *query_t)(HPSS, PSS_QUERY_INFORMATION_CLASS, void *, DWORD);
    typedef DWORD (WINAPI *free_t)(HANDLE, HPSS);
    HMODULE kernel = GetModuleHandleW(L"kernel32.dll");
    capture_t capture = (capture_t)GetProcAddress(kernel, "PssCaptureSnapshot");
    query_t query = (query_t)GetProcAddress(kernel, "PssQuerySnapshot");
    free_t release = (free_t)GetProcAddress(kernel, "PssFreeSnapshot");
    if (!capture || !query || !release) {
        return PyErr_SetFromWindowsErr(ERROR_CALL_NOT_IMPLEMENTED);
    }
    error = capture(process, PSS_CAPTURE_NONE, 0, &snapshot);"""
if not (text.count(old) == 1):
    raise ValueError("Required build input or source patch precondition failed")
text = (
    text.replace(old, new)
    .replace("error = PssQuerySnapshot(snapshot,", "error = query(snapshot,")
    .replace("PssFreeSnapshot(process, snapshot);", "release(process, snapshot);")
)
p.write_text(text)
p = src / "Modules/_winapi.c"
backup = root / "_winapi.c.original"
if not backup.exists():
    backup.write_bytes(p.read_bytes())
text = backup.read_text()
old = """    result = NeedCurrentDirectoryForExePathW(exe_name);"""
new = """    // Prefer the OS implementation; XP lacks this exported function.
    typedef BOOL (WINAPI *need_directory_t)(LPCWSTR);
    HMODULE kernel = GetModuleHandleW(L"kernel32.dll");
    need_directory_t need_directory = (need_directory_t)GetProcAddress(
        kernel, "NeedCurrentDirectoryForExePathW");
    if (need_directory) {
        result = need_directory(exe_name);
    }
    else if (wcschr(exe_name, L'\\\\')) {
        result = TRUE;
    }
    else {
        // The documented rule checks existence, including an empty value.
        SetLastError(ERROR_SUCCESS);
        DWORD length = GetEnvironmentVariableW(
            L"NoDefaultCurrentDirectoryInExePath", NULL, 0);
        result = (length == 0 && GetLastError() == ERROR_ENVVAR_NOT_FOUND);
    }"""
if not (text.count(old) == 1):
    raise ValueError("Required build input or source patch precondition failed")
text = text.replace(old, new)
p.write_text(text)
patch = []
for name, relative in [
    ("pyproject.props", "PCbuild/pyproject.props"),
    ("posixmodule.c", "Modules/posixmodule.c"),
    ("_winapi.c", "Modules/_winapi.c"),
]:
    if not (root / (name + ".original")).exists():
        continue
    original = (root / (name + ".original")).read_text(encoding="utf-8-sig")
    updated = (src / relative).read_text(encoding="utf-8-sig")
    patch.extend(
        difflib.unified_diff(
            original.splitlines(True), updated.splitlines(True), fromfile="a/" + relative, tofile="b/" + relative
        )
    )
(root / "python-yy.patch").write_text("".join(patch))
print("Patched only private CPython sources")
