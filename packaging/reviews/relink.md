# Static Qt relinking

This procedure uses the public Studio, Kit and Core sources and the Longreach
revision recorded in the package. Run in a disposable build area. Keep the
original SDK and its installed archives intact. The SDK reviews describe the
control experiment. Replacing Qt in a public release requires repeating the
qualification for that new input.

## Build a reference

1. Use the three revisions in `BUILD-INFO.json` (or `SOURCES.md`). Check them
   out side by side as `retrolarium-studio`, `retrolarium-kit` and
   `retrolarium-core`. Obtain the matching Longreach source, including its Qt
   patches. Follow [the build guide](../../docs/developing.md) for the target.
   Compare the compiler, architecture, Qt configuration and static plugins with
   the target review.
2. Use the same version and export `SOURCE_DATE_EPOCH` from the build record
   before configuring, compiling resources and linking. Retain the build
   directory, including generated sources and all application objects. To build
   just the Studio executable use the native configuration in
   [Windows](../../tools/windows/native.py) or
   [POSIX](../../tools/build/posix_worker.py) and build the `retrolarium-studio`
   target. For a Windows installer also build `retrolarium-setup`. None of these
   native targets needs a ROM.
3. Save the original hashes, maps and link commands. With Ninja use
   `ninja -t commands retrolarium-studio.exe` in the native build directory.
   With Unix Makefiles use `CMakeFiles/retrolarium-studio.dir/link.txt`. Check
   the Qt plugin archives and platform runtime arguments as well as QtCore. For
   Windows capture LLD's archive selection with `-Wl,--Xlink=/verbose`.

## Replace Qt

For an arbitrary change, rebuild Qt in a fresh prefix with the corresponding
Longreach recipe, applying the change to the unpacked sources after the
Longreach patches. Keep the same target, ABI and configuration. Configure a new
native build with `CMAKE_PREFIX_PATH` pointing to this installation. Check the
resolved `Qt5_DIR` and the archive paths in the final link command. Build again,
regenerating application objects for changes to headers or ABI. The result can
be tested in a separate copy of the package. Keep the runtime and resources next
to the executable as in the original installation.

For the bounded RC.15 experiment only one translation unit changes. Obtain
`qtbase/src/corelib/text/qstringlist.cpp` from the
[pinned source archive](../../resources/licenses/qt-llvm-extra/manifest.json).
The file SHA-256 is
`5737bcb1ca84dabbfea2dfd2c2254ca76c8c9dfc1e417952dfc84efaea28ffc1`. Insert the
following first line in `QtPrivate::QStringList_sort`. The volatile read keeps
an observable marker in a linked function without changing the sort result.

```cpp
    static const volatile char marker[] = "Retrolarium-Q5-QtCore-5.15.19"; (void)marker[0];
```

The modified source SHA-256 is
`6952e523f840b9ab8913ff53058f5ecde87edec4d07e357c5e43521530310c2d`. In the
pinned SDK set `qt` to its installed Qt prefix and `cxx` to a Bash array
containing the compiler and target arguments below. Use an empty directory with
the modified source.

| Target      | Compiler and target arguments                                                                                                                        |
| ----------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| win-i386    | `/opt/llvm-runtime-xp/bin/i686-w64-mingw32-clang++ --target=i686-w64-windows-gnu --sysroot=/opt/sysroot-xp`                                          |
| win-amd64   | `/opt/llvm-runtime-xp/bin/x86_64-w64-mingw32-clang++ --target=x86_64-w64-windows-gnu --sysroot=/opt/sysroot-xp`                                      |
| linux-amd64 | `/opt/llvm-runtime-lucid/bin/target-cxx --sysroot=/opt/sysroot-lucid`                                                                                |
| macos-amd64 | `/usr/local/osxcross/bin/x86_64-apple-darwin20.4-clang++ -femulated-tls -isysroot /usr/local/osxcross/SDK/MacOSX11.3.sdk -mmacosx-version-min=10.13` |

```bash
cp "$qt/lib/libQt5Core.a" .
"${cxx[@]}" -std=c++17 -fPIC -O2 -DQT_STATIC -DQT_BUILD_CORE_LIB -DQT_NO_DEBUG \
    -I"$qt/include" -I"$qt/include/QtCore" \
    -I"$qt/include/QtCore/5.15.19" -I"$qt/include/QtCore/5.15.19/QtCore" \
    -c qstringlist.cpp -o qstringlist.o
/opt/llvm-21/bin/llvm-ar rcs libQt5Core.a qstringlist.o
/opt/llvm-21/bin/llvm-ar t libQt5Core.a | grep -cx qstringlist.o
sha256sum "$qt/lib/libQt5Core.a" libQt5Core.a
```

Require exactly one member named `qstringlist.o`. From the native build
directory replay the final link command, replacing **every** occurrence of the
original `libQt5Core.a` (including doubled slashes) with the absolute path to
the new archive. Use separate output and map paths. Repeat for the setup worker.
Check the marker is present only in the new executables, verify the changed
archive on the link line and compare `llvm-readobj --needed-libs` output
excluding file names.

Launch each Studio build with `--screenshot <new-path.png> --size 1280x960` in
the same OS session. On a headless Linux guest use `xvfb-run -a`. On Windows
provide the architecture-matched private runtime. Verify that both captures are
valid, nonempty and identical within that guest. This exercises Qt startup,
layout and painting. It does not exercise gameplay or qualify a new installer.
