# Evidence for the four LLVM SDKs

These checks use the 0.3.0-rc.15 source set. Keep the four records pending until
the remaining decisions on the target pages have been made. The owner still
needs to approve distribution.

| Source                                                                                                    | Commit                                     |
| --------------------------------------------------------------------------------------------------------- | ------------------------------------------ |
| [Studio](https://github.com/Retrolarium/retrolarium-studio/tree/bcf8fbfed471ca466877d3c381b5e028e94c5e91) | `bcf8fbfed471ca466877d3c381b5e028e94c5e91` |
| [Kit](https://github.com/Retrolarium/retrolarium-kit/tree/7359b3ddafa02eae8760ad8e014bdb1b15235216)       | `7359b3ddafa02eae8760ad8e014bdb1b15235216` |
| [Core](https://github.com/Retrolarium/retrolarium-core/tree/bc7983c52fba51b9f57bb938150439cc9746450f)     | `bc7983c52fba51b9f57bb938150439cc9746450f` |
| [Longreach Qt](https://github.com/OpenKaryon/longreach-qt/tree/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31)  | `0fd6e6f3ae0b53de692e0734ae50f13c20c42b31` |

## Q1. Build identity

Use the immutable Docker IDs in [the registry](../release-qualification.json).
The IDs matched the build target definitions, package metadata, release manifest
and local images. Each image carried the recorded Longreach commit in
`org.opencontainers.image.revision`. The target pages give the separate
[Longreach `input-sha256` label](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/scripts/build/ensure-image.py).
All four SDKs reported Qt 5.15.19 and Clang 21.1.8. The inspected histories
include the Qt prefix and CMake toolchain copies. These are local consistency
checks. The labels do not constitute signed provenance.

An independent check replayed the input hashes using the original Docker build
commands and
[Longreach's image builder](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/scripts/build/ensure-image.py#L596-L613).
Both the initial log values and the final labels matched all four targets. The
two Windows labels stayed constant. Linux initially lacked the 45 Lucid
packages. The macOS build initially lacked the Qt 5.15.19 source, LLVM 14.0.6
and MacOSX 11.3 and 10.7 SDK inputs. The builder updates the label after
fetching missing inputs. Compare the final image with the exported SDK archive
and its OCI configuration, especially when its ID differs from the earlier
Docker export step.

The check compared 214 recipe files across two checkouts at the pinned commit.
Of 262 download inputs it hashed 13 locally and used the saved build digests and
matching recipe pins for the other 249. The SDK export hashes and image
configuration IDs were checked for all four targets. This verifies consistency
with the recorded inputs. It does not independently recover every download.

Repeat the **Qt build stage** using the target Dockerfile at the recorded
revision. Resolve its inputs from
[the Longreach source register](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/scripts/fetch/sources.json).
Use the [Qt archive](../../resources/licenses/qt-llvm-extra/manifest.json) with
SHA-256 `173c2326dae138bbb0d98921e9d911e55c00163d93a6db29f294b5e19ff306ae`. The
public download and local build input matched.

For the control, use an offline disposable container on the pinned SDK. Mount an
empty volume with `volume-nocopy` over the installed Qt prefix, remove its bin
directory and the target wrapper bin directory from `PATH`, and unset the final
SDK's `CC` and `CXX`. Keep the underlying cross compiler, sysroot, runtime
libraries and OpenSSL. Bind the recipe scripts, patches and archive read-only at
the `build-qt` stage's `/src` paths. Run its Qt build command with a fresh build
tree, nine jobs and the gpl-enabled profile. Compare `qt-config.summary`, the
prefix path list and all static archives. Use the following commands at both
prefix roots with LF output.

```sh
find . -type f -o -type l | LC_ALL=C sort > /out/files.txt
find . -type f -name '*.a' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > /out/archives.txt
sha256sum qt-config.summary /out/files.txt /out/archives.txt
```

Count a Qt archive once per target if the Studio or setup map or verbose COFF
trace identifies a contributing member. Match its basename to a unique path in
the installed prefix. Compare the original and rebuilt archive hashes before
interpreting any differences. The WebView resource timestamps are eight-byte
big-endian milliseconds since the Unix epoch. For COFF also compare the checksum
field of the corresponding section definition against the section data. Keep the
original bytes for both manifests. No application link used QtWebView.

This isolates Qt reproducibility from the bootstrap of LLVM, system packages and
the Apple SDK. It does not reproduce the container manifest, compiler or sysroot
from scratch. Use the Dockerfiles and source register for those inputs.
Requalify after any SDK change.

## Q2. Native linkage and shipped files

Inspect the six RC assets with
[the matrix reader](../../tools/release_matrix.py). Package and payload hashes,
source IDs, tool manifests, runtime paths and then-current notices matched. Both
NSIS installers contained the matching portable payload, setup manifest and
private VC100 DLL. The inventories included 1,592 files in each ZIP, 1,172 in
the DEB and 1,627 in the PKG. These counts precede the notice additions below.

Read four Studio maps, four MAME maps and two Windows worker maps alongside
their actual link commands. Compare with `llvm-readobj --needed-libs` on every
native payload, deduplicating equal files by SHA-256. Include both Windows
bootstraps and the extracted workers. A library on a link line may contribute no
objects. A dependency opened at runtime can be absent from an import table. The
GUI runs complement the static inventory.

All four Studio links contain Qt Core, Gui, Widgets, Svg, image plugins (GIF,
ICNS, ICO, JPEG, SVG, TGA, TIFF, WBMP and WebP), HarfBuzz, JPEG, PNG and PCRE2.
Concurrent was listed for Studio without a confirmed member. All four MAME
builds use the console drivers and Lua. The maps include BGFX, FLAC, SQLite and
ymfm. Review the
[pinned MAME, SDL and Windows sources](../../tools/windows/inputs.lock.json) and
the [macOS bridge](../../tools/mame/macos) together with MAME's own COPYING and
legal directory.

## Q3. What to ship with the next build

- All 39 original source-index URLs responded anonymously. These were
  availability probes, including partial responses. Independently, all 26 locked
  downloads retained in the RC workspaces matched their SHA-256 pins. The Qt
  archive, ten upstream LLVM, MinGW and GCC notice inputs and the additional X11
  and POSIX Python sources were checked separately.
- The
  [Kit manifest](https://github.com/Retrolarium/retrolarium-kit/blob/7359b3ddafa02eae8760ad8e014bdb1b15235216/src/retrolarium_kit/core/toolchains/manifest.json)
  pins cc65, AS and p2bin. Recursive public gitlinks for accurate-kosinski,
  clownlzss and their two distinct clowncommon revisions matched every platform.
  Read `assembler_build` in Windows BUILD-INFO and `host_build_environments` in
  the POSIX packaged Kit manifests. The bundled AS source SHA-256 is
  `3c60c3b53a9392a5c5ab14303fca7dc50bef4bd11d0a540eaf73592a12cf07fc` for the
  Windows adaptation and
  `355b67422db3c61511d224019347b5e83c89359830570d68dd57841087697aef` for the
  POSIX source. Keep each matching archive with the tools.
- Repeating the Qt scan reproduced all 60 original notice hashes. The expanded
  [inventory](../../resources/licenses/qt-3rdparty/manifest.json) includes D-Bus
  headers and 13 Wayland protocol attributions. The
  [TIFF and WebP texts](../../resources/licenses/qt-llvm-extra/manifest.json)
  match the same source archive. See
  [the generator instructions](../../docs/developing.md#qt-notices-and-corresponding-sources).
- The old packages omitted the two OFL files named in their notice index. The
  common notice directory now contains both, the
  [X11 notices](../../resources/licenses/linux-x11/manifest.json) and the
  [macOS OpenSSL text and POSIX source list](../../resources/licenses/posix-python/manifest.json).
  Repeat notice verification on the actual new packages. Recheck all generated
  links after publication of the source revisions. Keep complete source
  materials, patches, licenses and build instructions available for the
  distributed versions. A reachable link alone does not establish completeness.

## Q4 and Q5

See the [Windows x86](win-i386.md) and [Windows x64](win-amd64.md) pages for the
distributor decisions and the [relink procedure](relink.md) for all targets. The
first control and modified builds used the same target settings within each
pair. With no explicit epoch the control binary can differ from RC.15 due to
resource timestamps and executable metadata. The separate replay uses
`SOURCE_DATE_EPOCH=1798374803`. Keep the exact replay distinct from the GUI
comparison. The latter uses the first pair and verifies the new marker,
unchanged imports, successful application exit and identical PNG bytes. Neither
experiment changes RC.15 or its local-only qualification markers.
