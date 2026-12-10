"""Compile libffi C plus GNU assembly with LLVM, retaining Microsoft's C ABI."""

from pathlib import Path
from msvc import LLVM, run


def build(c):
    import zipfile
    from runtime import unzip

    root = c.root
    source = root / "ffi"
    unzip("libffi-3.4.4-src.zip", source)
    header_root = root / "ffi-headers"
    if not header_root.exists():
        header_root.mkdir()
        with zipfile.ZipFile(Path("/inputs/libffi-3.4.4-bin.zip")) as archive:
            for name in archive.namelist():
                rel = Path(*Path(name).parts[1:])
                if not rel.parts or name.endswith("/") or (rel.suffix != ".h" and rel.name != "LICENSE"):
                    continue
                target = header_root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
    headers = root / "ffi-headers" / ("win32" if c.arch == "x86" else "amd64") / "include"
    inc = [headers, source / "include", source / "src/x86"]
    names = ["prep_cif", "types", "raw_api", "java_raw_api", "closures", "tramp"]
    files = [source / "src" / (name + ".c") for name in names]
    files += [source / "src/x86" / ("ffi.c" if c.arch == "x86" else "ffiw64.c")]
    objects = c.compile("libffi", [(p, inc, ["FFI_BUILDING_DLL"], []) for p in files])
    folder = root / "objects/libffi"
    asm = source / "src/x86" / ("sysv.S" if c.arch == "x86" else "win64.S")
    generated = folder / "llvm-ffi.s"
    text = folder / "preprocessed.s"
    run(
        LLVM / "clang",
        "--target=" + c.target,
        "-E",
        "-P",
        "-x",
        "assembler-with-cpp",
        "-U_MSC_VER",
        "-D__USER_LABEL_PREFIX__=" + ("_" if c.arch == "x86" else ""),
        *["-I" + str(p) for p in inc],
        asm,
        "-o",
        text,
    )
    prefix = ".def @feat.00; .scl 3; .type 0; .endef\n.set @feat.00, 1\n" if c.arch == "x86" else ""
    generated.write_text(prefix + text.read_text())
    run(LLVM / "clang", "--target=" + c.target, "-c", generated, "-o", folder / "assembly.obj")
    output = root / "python-out/libffi-8.dll"
    c.link(
        output,
        objects + [folder / "assembly.obj"],
        [root / "yy-link/yy.lib", "kernel32.lib", "advapi32.lib", "ole32.lib"],
    )
    return output, headers
