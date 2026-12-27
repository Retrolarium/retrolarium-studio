# linux-amd64 redistribution review

Pending owner review. The supported baseline under evaluation is Linux x86_64;
glibc >= 2.34; GLIBCXX >= 3.4.30. SDK image
`sha256:0c95b6323e35faf5382f5c2df0c4e13fca0223171c63b80a9fc71df4f08bd86b`.

## RC.13 SDK

The release profile uses the LLVM 21 image built from Longreach Qt
`0fd6e6f3ae0b53de692e0734ae50f13c20c42b31`. Verify the image ID and
`org.opencontainers.image.revision` label together. Repeat the checks below with
this image before public release. The previous binary comparisons and link maps
apply only to the earlier image.

## Previous image evidence

`sha256:37881745f5ab30e25fbe0274558b63aef48e96aeb96050e561b8c418f1edde31`

The image history and labels identify the Ubuntu Lucid amd64 sysroot, glibc
2.11, the gpl-enabled example build and the `bundled-xinput-str-sizeof-v1`
overlay. The final COPY and RUN entries match
`docker/qt5/linux/Dockerfile-xcb-compat` from
[ce6f1b4](https://github.com/OpenKaryon/longreach-qt/commit/ce6f1b4a4a47c0d2c9c81493f9474f9a8cc9c749).
This is a derived image. Reproduce the overlay on its base SDK when comparing
the bundled XInput repair. The overlay recipe, both C files and the toolchain
did not change between that revision and the reference below.

Read the history with `docker history --no-trunc IMAGE_ID` and inspect
`Config.Labels` by immutable ID. For each file below, compare the recipe at
`2c5327f` with the installed bytes from
`docker run --rm --network none --entrypoint /bin/cat IMAGE_ID PATH`. The
SHA-256 values matched on both sides.

| Recipe input                                 | Installed path                                   | SHA-256                                                            |
| -------------------------------------------- | ------------------------------------------------ | ------------------------------------------------------------------ |
| `scripts/tests/qt5-xcb-lucid-link.c`         | `/opt/longreach-xcb-compat/qt5-xcb-lucid-link.c` | `782fd7dfe988ba2124f524caaa5978fc9ef58e3699096108d9d21eea409b22b3` |
| `scripts/build/qt5-lucid/xcb-lucid-compat.c` | `/opt/longreach-xcb-compat/xcb-lucid-compat.c`   | `29924ba1623a51c252ad3d0a4f395688367679c5345c6a7f849b4f14d31bc82f` |
| `cmake/qt5/toolchain-linux-lucid-llvm.cmake` | `/opt/llvm-runtime-lucid/toolchain.cmake`        | `09f2cae101e5df446040f87095d0fdcc56efd9a0b67a5d4a0a7d5ffe8194d4da` |

The image predates the reference commit and carries no Git revision label. These
checks establish agreement for the listed inputs. The original build checkout
and the full Qt patch set cannot be inferred from that agreement.

## Rebuild and compare

Use
[Longreach Qt](https://github.com/OpenKaryon/longreach-qt/tree/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31)
as the recipe reference for `make qt5-linux-amd64 LICENSE_PROFILE=gpl-enabled`.
The image reports static OpenSource Qt 5.15.19. Verify the actual image history,
profile, archive hashes and patch set against a clean rebuild before approval. A
matching Qt version alone cannot establish that the build inputs match.

Qt and LLVM 21.1.8 archive URLs and SHA-256 values are in the
[Qt](../../resources/licenses/qt-llvm-extra/manifest.json) and
[LLVM](../../resources/licenses/llvm-runtime/manifest.json) manifests. Compare
the original [Qt notices](../../resources/licenses/qt-3rdparty/manifest.json)
with this target. Their previous reviewed image ID differs. Include the Qt LGPL
text and all applicable third-party notices. Verify the components of
compiler-rt, libc++, libc++abi and libunwind against the actual map.

Build with `make build-linux-amd64` as described in
[development](../../docs/developing.md). Check the private Studio and MAME link
maps, dynamically loaded dependencies and packaged notices. Check the generated
source index against downloads accessible without signing in, including
recursive dependencies. Demonstrate rebuilding and relinking the application
with a modified Qt from published inputs before approval.

## Target-specific checks

Use the XCB compatibility image variant and verify its `libxcb-lucid-compat`
archive. The Studio link command includes Core, Gui, Widgets, Svg, Concurrent,
DBus, XcbQpa, WaylandClient, XKB, XCB and image plugins. Reconcile system
dependencies with the private SDL, ncurses, Python 3.11.18 and OpenSSL notices
in the DEB.

The Kit wheel builds four dynamic glibc tools on manylinux2014. Studio builds
those programs independently with Longreach LLVM. Inspect the DEB's actual ELF
imports and version requirements. Use `abi_providers` in `BUILD-INFO.json` to
identify the files setting the package floor. Verify the installed package on
Ubuntu 22.04 and Debian 12.

## Previous link map observations

The x86_64 Studio map contains members of Qt Core, Gui, Widgets, Svg, DBus,
XcbQpa, WaylandClient, GlxSupport and XkbCommonSupport. It also shows XCB
compatibility, Wayland shell plugins, HarfBuzz, PCRE2, JPEG, PNG, libc++,
libunwind and compiler-rt. The link command lists Concurrent, but the inspected
map does not identify a member from that archive. Keep the system FreeType
dependency distinct from a bundled static copy.
