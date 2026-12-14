# linux-amd64 redistribution review

Pending owner review. The supported baseline under evaluation is Linux x86_64;
glibc >= 2.34; GLIBCXX >= 3.4.30. SDK image
`sha256:37881745f5ab30e25fbe0274558b63aef48e96aeb96050e561b8c418f1edde31`.

## Rebuild and compare

Use
[Longreach Qt](https://github.com/OpenKaryon/longreach-qt/tree/2c5327f59827c688509f4bef2eab27551085c707)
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

## Link map observations

The x86_64 Studio map contains members of Qt Core, Gui, Widgets, Svg, DBus,
XcbQpa, WaylandClient, GlxSupport and XkbCommonSupport. It also shows XCB
compatibility, Wayland shell plugins, HarfBuzz, PCRE2, JPEG, PNG, libc++,
libunwind and compiler-rt. The link command lists Concurrent, but the inspected
map does not identify a member from that archive. Keep the system FreeType
dependency distinct from a bundled static copy.
