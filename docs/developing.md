# Retrolarium Studio: running from source and packaging

This page is for people who build the studio themselves. Players need only the
user guide (`user_guide.md`).

## Adding a game

The [agent guide](../AGENTS.md) maps the repositories and task guides across
Retrolarium.

Follow [Adding a game: agent workflow](adding_game.md) for reconstruction,
annotation, resource contracts, Kit/Studio integration, revision acceptance and
coordinated PRs. New source repositories start directly at the
[maintained-source standard](source_project_standard.md), without recreating old
research releases or standalone editors. The
[agent assignment template](agent_game_task.md) defines ownership and required
evidence for a full integration or bounded source task. The
[NES agent pilot](nes_agent_pilot.md) supplies a smaller source/assets/Studio
exercise for validating those instructions in an independent session.

## What a studio from a checkout looks for

The installed studio carries everything next to its program. Set
`RETROLARIUM_DEV=1` when running a source build with host tools. Without that
explicit flag, Python and Kit launchers are not discovered on PATH (nor is host
Python discovered through the Windows registry). Installed-package acceptance
must leave the flag unset.

A studio built from source finds its parts like this:

- **Retrolarium Kit**, which reads and writes the project and builds the ROM:
  the `RETROLARIUM_KIT` environment variable (`rltool` or `rltool.py`),
  `kit/rltool.py` next to the studio, a `../retrolarium-kit/rltool.py` up to six
  folders above the studio's own folder, then `rltool` on `PATH` in dev mode.
  `rltool.py` runs with `python/python.exe` next to the studio, else host Python
  in dev mode.
- **MAME** (`consoles.exe`): `RETROLARIUM_MAME`, the one chosen in File →
  Settings, or `mame/consoles.exe` next to the studio.
- **Game disassemblies**: Open ROM downloads them from the RetrolariumLab
  organisation on GitHub. For a test archive, set `RETROLARIUM_GAMES_SOURCE` to
  a URL or path with `{repository}` in it.

## Building and packaging with LLVM

Use Python 3.11+, GNU make and Docker with Linux containers. Clone Studio, Core
and Kit as siblings; Core and Kit HEAD must match `.github/core-ref` and
`.github/kit-ref`. Build the Longreach LLVM images listed by immutable ID in
[`tools/build/targets.json`](../tools/build/targets.json). A moved `latest` tag
does not silently select a different SDK. Windows also needs the Longreach
checkout specified in the
[Windows review](../packaging/reviews/windows-longreach.md) and
[verified inputs](../tools/windows/README.md) for Longreach CRT. Export the
input directory for both Windows workers. Without it only the legacy local
Windows recipe is available.

```sh
make                          # help; does not start a build
export RETROLARIUM_WINDOWS_INPUTS=/path/to/verified-archives
make build-win QT_KIT=../longreach-qt JOBS=4 VERSION=0.3.0-local
make build-linux-amd64 JOBS=4 VERSION=0.3.0-local
make build-macos-amd64 JOBS=4 VERSION=0.3.0-local
make build-all QT_KIT=../longreach-qt JOBS=4 VERSION=0.3.0-local
```

The four independent targets are `build-win-i386`, `build-win-amd64`,
`build-linux-amd64` and `build-macos-amd64`. There are no separate XP/Win7
targets. They may run together with `make -j`, provided RAM and disk space
permit; `JOBS` is the compiler count **per target**. Keep at least 16 GiB free
for a cold Windows build and additional room for the POSIX runtimes.

Make is optional; the same commands are Python entrypoints:

```sh
python3 tools/build/win.py --arch i386 --qt-kit ../longreach-qt --jobs 4
python3 tools/build/win.py --arch amd64 --qt-kit ../longreach-qt --jobs 4
python3 tools/build/linux.py --jobs 4
python3 tools/build/macos.py --jobs 4
```

All entrypoints accept `--version`, `--out` and `--work`. Scratch, input
downloads, logs and receipts default to `build/<target>`; final deliverables are
copied into `build/release` (`OUT` in make). Longreach CRT builds use a fresh
offline container. The Windows `receipt.json` records download hashes, SDK
metadata, linker map hashes and build stages. `BUILD-INFO.json` records the
source revisions, SDK ID, CRT receipt and qualification status. The GUI driver
is built for private acceptance and excluded from installers.

| Target        | Installer / archive                                       | Runtime                                                 |
| ------------- | --------------------------------------------------------- | ------------------------------------------------------- |
| `win-i386`    | `RetrolariumStudio-<version>-win-i386-setup.exe`, `.zip`  | XP SP3+; private Python/SSL with YY-Thunks              |
| `win-amd64`   | `RetrolariumStudio-<version>-win-amd64-setup.exe`, `.zip` | Windows 7 SP1+; private Python/SSL with YY-Thunks       |
| `linux-amd64` | `RetrolariumStudio-<version>-linux-amd64.deb`             | Private Python 3.11.18; glibc >=2.34, GLIBCXX >=3.4.30  |
| `macos-amd64` | `RetrolariumStudio-<version>-macos-amd64.pkg`             | x86_64; packaged Python 3.11.9, deployment target 10.13 |

Studio and Core helpers use the static Longreach Qt SDK. Assemblers and MAME/SDL
are compiled with LLVM; Windows Python, OpenSSL and the installer are also
source-built with LLVM. macOS Python is an explicitly pinned **prebuilt LLVM
dependency** from python.org: its Framework component is extracted as data,
thinned to x86_64 and relocated. Tcl/Tk, Tkinter, pip, tests and developer files
are omitted. No target interpreter or installer script is executed while
cross-building. Its original installer license and stdlib license are retained.
Linux includes a hash-pinned Python 3.11.18 `install_only` distribution from
python-build-standalone, with its dependency notices and a pinned CA bundle. It
does not use or require system Python. Runtime tests, Tkinter, pip, headers and
static libraries are omitted. MAME uses Debian's runtime ABI on Linux; the Qt
SDK's older glibc baseline is not the minimum of the complete package. Every
packaged ELF, including Python extensions, contributes to dependency calculation
and the recorded ABI requirements. A build refuses requirements above the
declared limits.

Linux Python's ABI3 shim uses a local SONAME and `$ORIGIN` RPATH after staging;
its relocation and resulting hash are recorded in `BUILD-INFO.json`. This
preserves the private dependency while allowing Debian's dependency scanner to
inspect it without ignoring missing libraries.

[`tools/build/targets.json`](../tools/build/targets.json) owns the minimum OS
contract for all four targets. Package READMEs, `BUILD-INFO.json` and release
notes use it directly. Linux currently requires glibc 2.34 and GLIBCXX 3.4.30;
this is an ABI floor, not acceptance of every distribution with those versions.

Both private Python launchers pass `-I -B` explicitly. The Linux build records
up to three package-relative paths for each maximum in `abi_providers`. The
macOS build scans every Mach-O slice and records the highest deployment
requirement, file path and slice count in `mach_o`. The package reader repeats
the scan on the final installed payload and compares those fields.

POSIX packages are generated in Linux containers. Debian dependencies come from
the actual binaries via `dpkg-shlibdeps`. The Linux build-tools layer uses a
dated, signature-checked Debian snapshot plus a hash-pinned CA bundle and
records its package inventory. macOS uses the SDK's `xar`, pinned source-built
`mkbom`, and gzip/odc-cpio for a component package with a real BOM. For a public
Mac build, run `make build-macos-amd64` on the reviewed Mac with its local
Docker engine and the exact pinned x86_64 image. The recipe records the host
model, system, virtualization and Docker server platform separately from the
container compiler SDK. The Docker recipe does not use host Xcode. The host
check alone cannot certify hardware, provenance or redistribution. Local Mac
candidates are unsigned and not notarized. Setting a deployment target does not
qualify support for that OS: accept the actual installed package on each
declared system before publishing it.

The [Windows recipe](../tools/windows/README.md) describes the compatibility
runtime and styled current-user installer. Its CRT-free bootstrap carries only
the Qt worker with Longreach CRT. The legacy VC100 profile adds its private CRT
assembly. The worker preserves emulator settings, adds shortcuts/file
association, and provides uninstall. The active `installer/src/load_config.cpp`
is still compiled into the LLVM-built NSIS bootstrap; it must not be deleted
with the superseded GCC producers.

### Windows setup timing

For a private measurement, append `--timings C:\Temp\setup.jsonl` to a silent
installation with `--silent --install-dir <absolute directory>`. Choose a new
absolute log path outside the installation. Each JSON line records a phase,
elapsed milliseconds since the Qt worker started measuring, a file count and
cumulative unpack/hash and write times. The enclosing NSIS launcher starts
earlier. Measure the whole process separately to include bootstrap and cleanup.
The normal installer writes no timing log.

## Four-platform release qualification

Local builds deliberately retain `local_only: true` and
`release_qualified: false`. Successful private acceptance does not qualify SDK
or runtime redistribution. After completing the independent per-target
[`release-qualification.json`](../packaging/release-qualification.json) review,
build fresh packages from clean coordinated sources with
`BUILD_ARGS=--public-release` (or `--public-release` on the Python command). The
worker repeats the qualification check. Pending records remain refusals; never
edit an old RC's markers to make it publishable.

```sh
make release-check VERSION=0.3.0 OUT=build/release
# equivalent:
python3 tools/release.py matrix build/release --version 0.3.0
python3 tools/release.py notes build/release --sevenzip 7zz
```

`matrix` reads the real ZIP, DEB ar/tar and PKG xar/gzip/odc-cpio payloads as
data and binds all six assets in `release-manifest.json`. It checks Kit host
selection, payload/source hashes, symlinks and private-data exclusions; it may
inspect local candidates without approving publication. `notes` requires the
complete matrix, matching clean source pins, exact notices and SDK review
evidence. It re-reads both Windows bootstraps and every compressed worker file
against the portable ZIP. No target code runs during inspection. There is no
legacy single-Windows fallback or qualification bypass.

See the [review evidence guide](../packaging/reviews/README.md) for SDK/CRT
attribution and relinking materials. Keep all four platforms while review is
pending. Upload the six deliverables, `SOURCES.md` and `SHA256SUMS.txt`. Use
`release-notes.md` as the description. Logs, inventories, ROMs and GUI reports
remain local and outside Git. Set the final changelog date and create tags only
when selecting the accepted release.

## Runtime acceptance and CI

GitHub native CI uses Clang on Linux and ClangCL (`-T ClangCL`, MSVC ABI with Qt
msvc2019_64) on Windows. The `MSVC` CMake branches apply to ClangCL too. Host
shared-Qt CI is separate from cross-built static package acceptance.
Security/ACL/race/negative checks and broad suites containing them run **only on
GitHub**. Local checks select positive cases explicitly.

Install candidates on the target VMs with `RETROLARIUM_DEV` unset, verify
install/update/uninstall and normal Kit/Build/Playtest behavior. Run the private
[GUI regression](gui_regression.md), [workflow matrix](gui_workflows.md) and
[display matrix](gui_displays.md) using local ROMs and reviewed hashes. Missing
fixtures and pending baselines are not PASS. Native file dialogs, network
downloads, Demo and Playtest need their own declared acceptance; a ROM-edit
matrix alone does not establish them.

Static Qt does not scan disk for platform plugins. Use the linked native
platform backend; these SDKs need not contain an `offscreen` plugin. Linux
headless positive checks can use Xvfb with xcb. The separate `tools/autotest`
runner remains available. Prepared-game tests are opt-in: pass
`--suite native --game-sources PATH`, or configure
`-DRETROLARIUM_GAME_TESTS=ON -DRETROLARIUM_GAME_SOURCES=PATH` for CTest. Missing
explicitly requested game inputs fail. Regular builds do not register these
cases. See the [test groups](../tests/integrations.json) and
[portable runner](../README.md#explicit-external-integrations).

The Win32 compatibility path resolves optional modern APIs at runtime. XP
canonical paths come from opened NT handles and DOS device mappings; unknown
mappings are refused. Older kernels that reject `OBJ_DONT_REPARSE` use a
single-component no-follow open and inspect the resulting handle. Directory
guards deny delete sharing and saves keep atomic handle-relative rename. These
properties require GitHub security/ACL/race checks; positive local GUI
acceptance does not establish them. Live report readers must allow delete
sharing or read a completed snapshot rather than block progress-file rename.

## Updating translations

Run `python tools/update_translations.py` with the Longreach image, or pass
`--qt-prefix path/to/host/Qt` to use that SDK's lupdate. Use `--add locale` to
add a language. The tool recognizes rlTr as translate, keeps English plural
forms only, and leaves new translations unfinished for human review.

Changed or removed source strings keep their old translations as `vanished`
entries for translators; they are not included in the compiled catalogs. Do not
pass `-no-obsolete` during routine updates. Docker updates on POSIX run with the
host UID/GID so newly added catalogs are owned by the developer. Before a test
build, complete active translations and run `tests/test_translations.py` to
check text, plural forms and Qt placeholders. Linguistic and visual review is
still needed when a translation changes.

## Qt notices and corresponding sources

`resources/licenses/qt-3rdparty/manifest.json` records the reviewed Qt source
archive, scanner SDK image ID, Longreach reference and hashes of all retained
notices. The inventory conservatively covers runtime source attributions in
Core, Gui, Widgets, Svg, Concurrent, D-Bus and the Wayland protocols. The
Wayland scanner groups shared client and compositor protocols under
qtwaylandcompositor. The scanner image identifies the tool that generated the
inventory. See [SDK reviews](../packaging/reviews/README.md) for per-target
linkage. Notices for unused optional components may remain; this avoids relying
on linker stripping to decide which copyright notices a package needs.

The current inventory was obtained with
`qtattributionsscanner --output-format json` from the actual static Qt 5.15.19
SDK, scanning `qtbase/src`, `qtsvg/src` and `qtwayland/src` from the exact Qt
archive (SHA-256 is in the manifest). Recreate it with
`python tools/update_qt_notices.py --sources PATH --scanner-json FILE --archive-sha256 HASH --sdk-image IMAGE_ID --longreach-commit COMMIT`.
The tool cross-checks all runtime metadata IDs and recovers `LicenseFiles`
arrays that the older scanner does not understand, including both JPEG texts.
Scanner warnings about newer CPE/PURL/comment fields are not taken as evidence
that a runtime component can be omitted.

Every producer copies the checked-in license texts and THIRD-PARTY.txt.
`release.py notes` verifies those exact bytes in all four packages. The prior
inventory does not automatically qualify a different LLVM image: re-audit its
sources/features and retain the independent SDK review gate. BUILD-INFO.json
stays inside the package; it is not a separate public download asset.
