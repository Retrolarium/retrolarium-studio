# macos-amd64 redistribution review

Pending owner review. The supported baseline under evaluation is macOS 10.13
(x86_64). SDK image
`sha256:1a092d89547ddc4b598bdf1bf1a9aaf2c6035f3ff9bc3e172ddd6a03c2e84ea9`.

## Rebuild and compare

Use
[Longreach Qt](https://github.com/OpenKaryon/longreach-qt/tree/2c5327f59827c688509f4bef2eab27551085c707)
as the recipe reference for `make qt5-macos-amd64 LICENSE_PROFILE=gpl-enabled`.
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

Build with `make build-macos-amd64` as described in
[development](../../docs/developing.md). Check the private Studio and MAME link
maps, dynamically loaded dependencies and packaged notices. Check the generated
source index against downloads accessible without signing in, including
recursive dependencies. Demonstrate rebuilding and relinking the application
with a modified Qt from published inputs before approval.

## Target-specific checks

The Studio link line includes Core, Gui, Widgets, Svg, Concurrent, DBus,
PrintSupport, the Cocoa platform and printer plugins, image codecs and Longreach
TLS support. Review the Python 3.11.9 universal installer, framework relocation,
OpenSSL, SDL framework, MAME and the frame bridge.

Use the reviewed Apple host with a local Docker engine for public packaging.
Verify its model, OS, SDK provenance, container identity and architecture.
Compare the x86_64 payload with the private build including `mach_o` in
`BUILD-INFO.json`, then run the installed application on 10.13.6 and Ventura.
Verify the in-window Playtest frame, controls and shutdown. A static deployment
scan cannot establish runtime compatibility.

## Link map observations

The x86_64 Studio map identifies Core, Gui, Widgets, Svg, PrintSupport, Cocoa,
Cocoa printer support, the Mac style, HEIF and JPEG 2000 plugins, FreeType,
HarfBuzz, JPEG, PNG, PCRE2, libc++, compiler-rt and Longreach snow TLS objects.
Concurrent and DBus occur on the link line. Neither archive contributed a named
member in the inspected map. Review the system frameworks separately from these
static dependencies.
