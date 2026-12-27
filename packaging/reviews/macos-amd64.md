# macos-amd64 redistribution review

Pending owner review. The supported baseline under evaluation is macOS 10.13
(x86_64). SDK image
`sha256:fdce895655550b3c9fbe30f1dfd0254c6dca25be8c801447a4742ef4ca8108d4`.

## RC.13 SDK

The release profile uses the LLVM 21 image built from Longreach Qt
`0fd6e6f3ae0b53de692e0734ae50f13c20c42b31`. Verify the image ID and
`org.opencontainers.image.revision` label together. Repeat the checks below with
this image before public release. The previous binary comparisons and link maps
apply only to the earlier image.

## Previous image evidence

`sha256:1a092d89547ddc4b598bdf1bf1a9aaf2c6035f3ff9bc3e172ddd6a03c2e84ea9`

The base OS label is 22.04. The history names x86_64 osxcross
`27d21e4977c9751d01199c7a226a6faf494c3dd9`, MacOSX11.3.sdk and the legacy
MacOSX10.7.sdk. The SDK stage in `docker/qt5/macos/amd64/Dockerfile` copies the
CMake file and appends the emulated TLS and forced snow TLS archive flags.
Reproduce this printf step before hashing. The Dockerfile and toolchain source
match the versions in
[bd615d7](https://github.com/OpenKaryon/longreach-qt/commit/bd615d702dbd277374690b01ec417ec43a595ddc).

Read the history with `docker history --no-trunc IMAGE_ID` and inspect
`Config.Labels` by immutable ID. For each file below, compare the recipe at
`2c5327f` with the installed bytes from
`docker run --rm --network none --entrypoint /bin/cat IMAGE_ID PATH`. The
SHA-256 values matched on both sides.

| Recipe input                            | Installed path                              | SHA-256                                                            |
| --------------------------------------- | ------------------------------------------- | ------------------------------------------------------------------ |
| `cmake/qt5/toolchain-macos-amd64.cmake` | `/opt/longreach-llvm/cmake/toolchain.cmake` | `30e5dea398b18d340ffee2543a7455930de8454362881cc48aeb8807224a0185` |

The image predates the reference commit and carries no Git revision label. These
checks establish agreement for the listed inputs. The original build checkout
and the full Qt patch set cannot be inferred from that agreement.

## Rebuild and compare

Use
[Longreach Qt](https://github.com/OpenKaryon/longreach-qt/tree/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31)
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

## Previous link map observations

The x86_64 Studio map identifies Core, Gui, Widgets, Svg, PrintSupport, Cocoa,
Cocoa printer support, the Mac style, HEIF and JPEG 2000 plugins, FreeType,
HarfBuzz, JPEG, PNG, PCRE2, libc++, compiler-rt and Longreach snow TLS objects.
Concurrent and DBus occur on the link line. Neither archive contributed a named
member in the inspected map. Review the system frameworks separately from these
static dependencies.
