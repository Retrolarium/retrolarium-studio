import os
from pathlib import Path

root = Path(os.environ.get("PYTHON_YY_ROOT", Path(__file__).resolve().parents[2] / "build/python-yy"))
p = root / "Python-3.14.6/Modules/posixmodule.c"
before = root / "posixmodule-before-xp-mkdir.c"
if not before.exists():
    before.write_bytes(p.read_bytes())
text = before.read_text()
helper = Path(__file__).with_name("python_yy_legacy_mkdir.inc").read_text()
marker = "/*[clinic input]\nos.mkdir\n"
if not (text.count(marker) == 1):
    raise ValueError("Required build input or source patch precondition failed")
text = text.replace(marker, helper + marker)
old = """        )) {
            error = GetLastError();
        }
    }
    if (!error) {
        result = CreateDirectoryW(path->wide, pSecAttr);"""
new = """        )) {
            error = GetLastError();
            if (error == ERROR_INVALID_SID) {
                if (win32_mkdir_legacy_sd(&secAttr.lpSecurityDescriptor, &sdSize)) {
                    error = ERROR_SUCCESS;
                }
                else {
                    error = GetLastError();
                }
            }
        }
    }
    if (!error) {
        result = CreateDirectoryW(path->wide, pSecAttr);"""
if not (text.count(old) == 1):
    raise ValueError("Required build input or source patch precondition failed")
p.write_text(text.replace(old, new))
print("XP mkdir descriptor compatibility added; no permissive fallback")
