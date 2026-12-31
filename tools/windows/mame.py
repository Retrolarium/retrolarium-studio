"""One multi-console MAME source profile, compiled with LLVM for x86 or x64."""

import shutil
from pathlib import Path
from msvc import run


def build(arch, jobs):
    root = Path("/build")
    recipe = Path("/recipe")
    triple = "i686-w64-mingw32" if arch == "x86" else "x86_64-w64-mingw32"
    for language in ["clang", "clang++"]:
        wrapper = Path("/opt/llvm-runtime-xp/bin/" + triple + "-" + language).read_text()
        if "-L/opt/sysroot-xp/lib" not in wrapper:
            raise ValueError("Unexpected SDK compiler wrapper")
        wrapper = wrapper.replace("-L/opt/sysroot-xp/lib", "-L/build/yybridge -L/opt/sysroot-xp/lib")
        dest = root / ("target-" + language)
        dest.write_text(wrapper)
        dest.chmod(0o755)
    build_sdl(arch, jobs, "/build/target-", recipe)
    build_consoles(arch, jobs)


def build_sdl(arch, jobs, compiler_prefix, recipe):
    root = Path("/build")
    triple = "i686-w64-mingw32" if arch == "x86" else "x86_64-w64-mingw32"
    shutil.copytree(recipe / "compat", root / "compat", dirs_exist_ok=True)
    (root / "sdl-toolchain.cmake").write_text(
        """set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_VERSION """
        + ("5.1" if arch == "x86" else "6.1")
        + """)
set(CMAKE_SYSTEM_PROCESSOR """
        + ("i686" if arch == "x86" else "AMD64")
        + """)
set(CMAKE_C_COMPILER """
        + compiler_prefix
        + """clang)
set(CMAKE_CXX_COMPILER """
        + compiler_prefix
        + """clang++)
set(CMAKE_RC_COMPILER /opt/llvm-runtime-xp/bin/"""
        + triple
        + """-windres)
set(CMAKE_C_FLAGS_INIT "-I/build/compat")
set(CMAKE_CXX_FLAGS_INIT "-I/build/compat")
"""
    )
    run(
        "cmake",
        "-S",
        root / "sdl-source",
        "-B",
        root / "sdl-build",
        "-G",
        "Ninja",
        "-DCMAKE_TOOLCHAIN_FILE=/build/sdl-toolchain.cmake",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_INSTALL_PREFIX=/build/sdl-install",
        "-DSDL_STATIC=ON",
        *[
            "-DSDL_" + option + "=OFF"
            for option in [
                "SHARED",
                "TEST",
                "TESTS",
                "WASAPI",
                "XAUDIO",
                "RENDER_D3D",
                "RENDER_D3D11",
                "RENDER_D3D12",
                "OPENGL",
                "OPENGLES",
                "VULKAN",
                "HIDAPI",
            ]
        ],
    )
    run("cmake", "--build", root / "sdl-build", "--parallel", jobs)
    run("cmake", "--install", root / "sdl-build")


def build_consoles(arch, jobs):
    root = Path("/build")
    triple = "i686-w64-mingw32" if arch == "x86" else "x86_64-w64-mingw32"
    run(root / "target-clang", "-O2", "-c", root / "compat/utime-msvcr100.c", "-o", root / "compat/utime-msvcr100.o")
    run(
        "make",
        "-j" + str(jobs),
        "-C",
        "3rdparty/genie/build/gmake.linux",
        "CC=clang",
        "CXX=clang++",
        "AR=llvm-ar",
        "LDFLAGS=-fuse-ld=lld",
        "config=release",
        cwd=root / "mame",
    )
    run(
        "make",
        "-j" + str(jobs),
        "BUILDDIR=build-windows-llvm",
        "SUBTARGET=consoles",
        "SOURCES=src/mame/nintendo/nes.cpp,src/mame/nintendo/vsnes.cpp,src/mame/nintendo/snes.cpp,src/mame/sega/mdconsole.cpp",
        "TARGETOS=windows",
        "CROSS_BUILD=1",
        "PTR64=" + ("0" if arch == "x86" else "1"),
        "OSD=windows",
        "USE_QTDEBUG=0",
        "USE_SDL=1",
        "CC=clang",
        "CXX=clang++",
        "CLANG_VERSION=21.1.8",
        "OVERRIDE_CC=/build/target-clang",
        "OVERRIDE_CXX=/build/target-clang++",
        "OVERRIDE_LD=/build/target-clang++",
        "OVERRIDE_AR=/opt/llvm-21/bin/llvm-ar",
        "WINDRES=/opt/llvm-runtime-xp/bin/" + triple + "-windres",
        "MAKEPARAMS=CC=/build/target-clang CXX=/build/target-clang++ LD=/build/target-clang++ AR=/opt/llvm-21/bin/llvm-ar",
        "ARCHOPTS_CXX=-DBGFX_CONFIG_RENDERER_DIRECT3D9=1 -DRETROLARIUM_MAME_XP=1 -I/build/compat -I/build/sdl-install/include",
        "LDOPTS=-Wl,-Map,/out/mame.map /build/compat/utime-msvcr100.o -L/build/yybridge -lyybridge -L/build/sdl-install/lib -lsetupapi -lhid -Wl,--gc-sections,--exclude-all-symbols,--error-limit=0",
        "SYMBOLS=0",
        "OPTIMIZE=2",
        "NOWERROR=1",
        "REGENIE=1",
        "NO_USE_PORTAUDIO=1",
        "NO_USE_PULSEAUDIO=1",
        "NO_USE_PIPEWIRE=1",
        "NO_USE_MIDI=1",
        "USE_TAPTUN=0",
        "USE_PCAP=0",
        cwd=root / "mame",
    )
    output = Path("/out/mame")
    output.mkdir(exist_ok=True)
    shutil.copyfile(root / "mame/consoles.exe", output / "consoles.exe")
    shutil.copyfile(root / "mame/COPYING", output / "COPYING")
    shutil.copytree(root / "mame/docs/legal", output / "legal", dirs_exist_ok=True)
    for folder in (root / "mame/3rdparty").iterdir():
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.is_file() and (
                path.name.lower().startswith(("license", "licence", "copying"))
                or folder.name == "libjpeg"
                and path.name == "README"
            ):
                dest = output / "legal/3rdparty" / folder.name / path.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
