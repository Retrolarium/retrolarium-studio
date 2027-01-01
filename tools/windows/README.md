# Windows packages through Linux LLVM

Run from the Studio checkout, with sibling `retrolarium-core` and
`retrolarium-kit` checkouts matching `.github/core-ref` and `.github/kit-ref`:

```sh
export RETROLARIUM_WINDOWS_INPUTS=/path/to/verified-archives
make build-win QT_KIT=/path/to/longreach-qt OUT=build/release
```

Use Python 3.11+ and Linux amd64 Docker. For the coordinated build use a clean
Longreach Qt checkout at the revision in the
[Windows review](../../packaging/reviews/windows-longreach.md). Prepare the
archive directory once using the component list below. The staged build reads
committed source snapshots and uses separate offline containers for x86 and x64.
`make -j2 build-win` compiles both in parallel. `JOBS` is per CPU. The two ZIPs
and setup programs go to `OUT`. The driver and receipt stay in each
architecture's scratch directory. The private VC100 compatibility build remains
available by omitting the input directory. It cannot produce a qualified public
package.

## Local Longreach CRT component builds

For a clean, offline trial use the compact Qt 5 Windows SDK for each
architecture. Set `IMAGE_ID` to the complete local Docker image ID
(`sha256:...`) and `CRT_COMMIT` to the full Longreach CRT revision expected in
that SDK. From the Studio checkout run

```sh
python tools/build/win_longreach.py --arch x86 --image "$IMAGE_ID" \
  --crt-revision "$CRT_COMMIT" --inputs "$INPUTS" \
  --out build/local-x86.json native assemblers dependencies
```

Repeat with `--arch x64`, its own image ID and a new receipt path. The command
reads committed Studio HEAD and the Core and Kit commits it pins from local Git
objects. Uncommitted changes are excluded. Each invocation uses a fresh Linux
container without network access, host SDK mounts or shared build caches. No
Windows executable runs. By default only the JSON receipt leaves the container.
Keep all build outputs outside Git.

Choose one or more stages.

- `native` builds Studio, the GUI driver, the Qt setup worker and helpers. It
  does not need `--inputs`.
- `assemblers` builds ca65, ld65, p2bin and ASL. Supply the ASL source archive
  named in the pinned Kit toolchain manifest under `windows-x86_64`. For each
  checkout in [the assembler lock](assembler-archives.json), including nested
  submodules, run
  `git archive --format=tar --output="$INPUTS/$COMMIT.tar" "$COMMIT"` using the
  listed commit in the corresponding repository.
- `kit` includes `assemblers`. It stages the pinned Kit sources with only the
  selected host's rebuilt tools and ASL source archive. It verifies the hashes
  against the assembler receipt and validates the resulting Kit manifest.
- `prerequisites` builds the Linux CPython freezer without Tkinter, then builds
  static zlib-ng and SDL for the selected Windows architecture. Supply the
  `python`, `zlib` and `sdl` archives from the input lock.
- `python-objects` uses the same inputs as `prerequisites` and builds the
  CPython core archive. It reads the pinned PCbuild file list with the
  cross-compiler. It does not link or run a Windows interpreter. On i686 the
  mmap module uses the LLVM Windows SEH backend for the final object only. Its
  LLVM IR is generated with the same GNU headers and ABI as the rest of the
  core. No MSVC compiler or SDK is needed.
- `python-link` includes the prerequisite and object stages. Also supply the
  [pinned MinGW-w64 5.0.3 archive](longreach-inputs.json). The recipe builds DLL
  and Unicode startup objects with Clang and links `python314.dll`,
  `python3.dll`, `python.exe` and `pythonw.exe`. The two Python DLL name sets
  must match the pinned CPython 3.14.6 Release ABI. The stable DLL forwards the
  upstream debug-only symbols even in Release.
- `python-extensions` includes `python-link` and `dependencies`. Supply the
  additional `bzip2`, `xz`, `mpdecimal` and `zstd` archives from the input lock
  and `mingw13` from the Longreach lock. Only the socket module needs its
  Hyper-V declarations. The worker links the same 20 extension modules as the
  packaged interpreter plus SQLite. It checks their entry points, Python and
  SQLite imports and references to YY-Thunks. On i686 the Windows SEH backend
  also compiles a small libffi call wrapper to preserve Windows exception
  handling in `_ctypes`. No modules run during this stage.
- `yy` builds the complete YY-Thunks DLL from the pinned `yy`, `mingw5` and
  `mingw13` archives. It checks the 92 production headers, entry point,
  initializer tables and exact exports (677 for x86 and 227 for x64). The XP DLL
  uses the eight unsuffixed ESENT names it needs. MinGW-w64 13 provides Win32
  API declarations for this translation unit. The compiler, CRT headers, library
  manifest and startup still come from the XP SDK and the pinned 5.0.3 CRT
  sources. The i686 SEH backend uses LLVM's stack-allocating helper. Its calling
  convention differs from the GNU probe-only helper.
- `python-runtime` includes `python-extensions` and `yy`. Supply the pinned `ca`
  bundle as well. This stages the interpreter, standard library without Tkinter,
  extension modules, SQLite and YY together. The receipt contains hashes of the
  staged binaries and the YY symbols used by the interpreter.
- `mame` includes `prerequisites` and `yy`. Supply the pinned `mame` archive as
  well. This builds the same Lua-enabled NES, VS, SNES and Mega Drive executable
  as the standard recipe. The worker checks its link map and YY imports. On XP
  the program must load without `bcrypt.dll`.
- `nsis` uses the pinned `nsis`, `scons`, `zlib` and `7zip` inputs. Clang builds
  the Linux packaging tools and the freestanding Windows stubs. The worker
  checks the architecture and ordinary and delay imports of all six Unicode
  stubs. The stubs must have no CRT imports.
- `dependencies` requires the SQLite, libffi source and OpenSSL ZIPs named in
  [the input lock](inputs.lock.json). It links a small ABI probe against all
  three static libraries.

The worker checks the SDK profile and library manifest, input hashes, PE
architecture, subsystem ceiling and runtime imports. Link maps also identify
Longreach CRT functions in Studio, the setup worker and the dependency probe.
The [x86](compat/yy-x86.def) and [x64](compat/yy-x64.def) import definitions
contain the public names of the pinned YY-Thunks build shipped for Python and
MAME in RC.15. Preserve the x86 stdcall suffixes. The linker generates import
libraries with llvm-dlltool. It needs no previous binary. The standalone Python
link and extension stages leave `yy_implementation_verified` false because they
only link against a definition. The `yy` stage independently verifies the DLL.
The `python-runtime` stage checks imports against the actual staged DLLs. Its
receipt explicitly records that no Windows code ran.

The CPython object stage exposes newer Windows declarations for selected
modules. Every core and extension unit uses CPython's semaphore-based condition
variables so the GIL layout stays identical across Windows header versions. Both
the SSL module and its generated wrappers select the Windows store API by
platform under Clang. XP exports `SHSetFolderPathW` by ordinal 232. The x86
build also resolves the five wide-string and environment operations absent from
XP's `msvcrt.dll` inside the interpreter. These adapters are specific to
CPython's call sites and are not exported. For minimum-OS acceptance, compare
the import names and ordinals of each PE with the target system libraries.
Verify real DLL loading, locale conversions, the file offset and time ABI, and
mmap handling on the minimum operating systems.

For a local installer, provide all of the above inputs plus `certifi-license`.
Use `package` to select every required stage in dependency order. For example,

```sh
python tools/build/win_longreach.py --arch x86 --image "$IMAGE_ID" \
  --crt-revision "$CRT_COMMIT" --version 0.3.0-local --inputs "$INPUTS" \
  --out build/x86.json --delivery build/x86-local package
```

Choose a new output directory per architecture. The worker compares the
installer payload and the portable ZIP with the staged files, checks the
bootstrap contents and checks imports of all shipped PE files. The host checks
the exported hashes. `delivery/` holds the installer, ZIP and checksums.
`testing/` holds the matching GUI driver, which is excluded from both packages.

These component builds always remain local. Use the coordinated command above
for release candidates.

## Assembler paths

ASL and p2bin receive UTF-8 arguments through their wide startup entry point.
The adapter in `compat/tool_paths.c` also handles file opens, removals and
environment lookups (including `AS_MSGPATH` and `PATH`). ASL expands relative
include paths in `bpemu.c` using the current directory for the selected drive.
Keep this directory in UTF-8 too. The narrow `stat` call in `MyGetFileTime`
belongs to the native message compiler `rescomp`, which runs on the build host.

Run `tests/test_windows_unicode_tools.py` with the installed Python on x86 and
x64. It checks interpreter startup, imports the Windows SSL bindings, runs
Python code on another thread and checks both absolute tool paths and the
relative wrapper, nested includes and binary input used by the Kit assembler
recipe.

## Legacy VC100 SDK and downloads

First build the Longreach Qt `qt5-win-i386-llvm21` and `qt5-win-amd64-llvm21`
images matching the IDs in `inputs.lock.json`. Tags are not trusted as identity.
The supplied Longreach checkout provides the matching CMake toolchain files.
`inputs.lock.json` pins archives by SHA-256, including MAME 0.289, SDL 2.32.10,
YY-Thunks 1.2.3, CPython 3.14.6, OpenSSL 3.5.7, native NSIS 3.13 and SCons.
Downloads and GitHub source fetches require network access on the first build;
TLS verification remains enabled. Keep at least 16 GiB free for a clean build (4
GiB for a verified warm cache) on the output and Docker data drives; the Windows
host preflight checks the Docker Desktop data location as well as `--out`. xwin
accepts the Microsoft SDK/CRT license when materializing the pinned SDK. Windows
redistributables are extracted as data on Linux; they are never executed by the
build.

The Kit assemblers use their existing pinned source revisions. ASL comes from
the Kit's checked corresponding-source archive, including its checked-copy XP
compatibility fix. Both architectures rebuild it from that same source; the
staged Kit manifest is updated to describe the actual bytes and source archive.
No Kit source checkout or pinned public payload is modified.

## Outputs

Deliverables are copied into `build/release`; scratch stays in `build/win-i386`
and `build/win-amd64`. Package names use `win-i386` and `win-amd64`; operating
system versions are minimum runtime requirements, not additional build targets.

- x86: Windows XP SP3 and later, also usable on later 64-bit Windows through
  WOW64.
- x64: Windows 7 SP1 and later.
- Both include NES/Famicom/FDS, Vs. System, SNES and Mega Drive MAME drivers.
- Both contain a private Python with SSL/CA roots and ctypes, selected-host Kit,
  native Core helpers, notices and source/build identities.

Coordinated Windows builds keep the input hashes, SDK receipt, per-stage results
and linker map hashes in `receipt.json` under a fresh per-target scratch
directory. Its `maps/` folder contains private linker maps for Studio, setup,
MAME, Python and YY-Thunks. The GUI driver, maps, receipts, ROMs and reports
stay out of packages and Git. The legacy VC100 build uses `provenance.json` and
`build-result.json` in its own scratch directory.

The CRT-free NSIS bootstrap extracts the Qt worker to a temporary directory and
forwards the command line. Longreach CRT needs only that worker. The legacy
profile also carries the two files of its private `Retrolarium.Setup.CRT`
assembly. The Linux worker checks `DependentLoadFlags=0x800` on both PE stages
and explicitly selects NSIS when inspecting the bootstrap. It compares all files
in the `RETROLARIUM-PKG1` payload to the portable ZIP without running target
code.

For unattended positive deployment checks use
`setup.exe --silent --install-dir C:\path\to\Studio` and
`Uninstall.exe --uninstall --silent`. Normal invocation still opens the Qt UI.
This mode uses the public application's installation identity, so use an
isolated VM and installation folder for acceptance. Its SDK licensing/relinking
review and actual-package acceptance remain required before publication.

## Compatibility patches

`patches/yy-clang.patch` adapts compiler syntax and readonly initializer tables.
`yy-sdk-types.patch` matches two current SDK declarations.
`yy-section-order.patch` puts table sentinels in separate COFF subsections:
Clang may reorder variables inside one subsection, which otherwise leaves some
cached API pointers outside the initialization bounds. Preloading and normal API
behavior remain enabled. The x86 client import archive explicitly preserves
C/stdcall symbol decoration.

The MAME patches supply optional API fallbacks and legacy audio handling. The
bundled Lua runtime converts UTF-8 filenames to wide Windows paths when loading
scripts and opening, renaming or deleting control files. Test Playtest with both
the project and the temporary directory under a path such as `Мой тест`. Verify
a changing frame, pause, resume and stop. A successful ROM build alone does not
exercise the Lua control script. Run the focused check with a local NES
cartridge on each Windows VM. It runs without sound in an isolated directory and
verifies script loading and a control file round trip.

```powershell
python tools/windows/check_lua_paths.py C:\Studio\mame\consoles.exe "D:\Private\game.nes"
```

The SDL build retains DirectSound/WinMM. Source pins and patches are the same
for both architecture profiles. YY targets XP for x86 and Win7 for x64. NSIS's
no-CRT stub is compiled with LLVM after small build-only adaptations in
`installer.py`; its Linux compiler and native build helpers use LLVM too.

## Acceptance and release boundary

The build command compiles product targets and ordinary configure probes. It
runs no security, ACL, race, negative-TLS or full test suite. Those tests belong
on GitHub. ROM-based GUI acceptance is local and separate. Use the generated GUI
driver against the installed package with `RETROLARIUM_DEV` unset, verify
approved edited/undo/redo/reopened ROM hashes and silent MAME playtest/Lua on XP
and Win7; also exercise x64 on Win7 and current Windows. Never add ROMs or
acceptance reports to Git.

## Public packages

Complete the [Windows review](../../packaging/reviews/windows-longreach.md) for
each image first. With `RETROLARIUM_WINDOWS_INPUTS` set as above, pass
`VERSION=<version> BUILD_ARGS=--public-release` to `make build-win`. For
`tools/build/win.py` the equivalent flags are `--longreach-inputs DIR`,
`--version <version>` and `--public-release`. The host and worker both require
reviewed SDKs, matching receipts and pinned sources. Keep the driver outside the
release directory. Follow the independent
[four-platform release check](../../docs/developing.md#four-platform-release-qualification)
and repeat installed-package acceptance on the new binaries.
