# win-amd64 redistribution review

Pending owner review. The supported baseline under evaluation is Windows 7 SP1
(x64). SDK image
`sha256:1ef9eaf4a0354fc50637960a6100477e366a170ebf45ec6ea41a3317620b0f71`.

## RC.13 SDK

The release profile uses the LLVM 21 image built from Longreach Qt
`0fd6e6f3ae0b53de692e0734ae50f13c20c42b31`. Verify the image ID and
`org.opencontainers.image.revision` label together. Repeat the checks below with
this image before public release. The previous binary comparisons and link maps
apply only to the earlier image.

## Previous image evidence

`sha256:22bdae7edcb685058fe53df3d833c8da203ceebc346ad7729bf8f058091e786f`

The image has no configuration labels. Its history records `XP_ARCH=amd64`,
`XP_CROSS=x86_64-w64-mingw32`, `XP_OPENSSL_LIBDIR=lib64`, the matching Qt
install prefix and the final example build. The SDK stage in
`docker/qt5/windows/Dockerfile` and the selected CMake file match the versions
in
[bd615d7](https://github.com/OpenKaryon/longreach-qt/commit/bd615d702dbd277374690b01ec417ec43a595ddc).

Read the history with `docker history --no-trunc IMAGE_ID` and inspect
`Config.Labels` by immutable ID. For each file below, compare the recipe at
`2c5327f` with the installed bytes from
`docker run --rm --network none --entrypoint /bin/cat IMAGE_ID PATH`. The
SHA-256 values matched on both sides.

| Recipe input                               | Installed path                         | SHA-256                                                            |
| ------------------------------------------ | -------------------------------------- | ------------------------------------------------------------------ |
| `cmake/qt5/toolchain-win-amd64-llvm.cmake` | `/opt/llvm-runtime-xp/toolchain.cmake` | `f86ee76b68f3501afdefb55f3a1c2d86e90b728eea0978971d037eca88d21f27` |

The image predates the reference commit and carries no Git revision label. These
checks establish agreement for the listed inputs. The original build checkout
and the full Qt patch set cannot be inferred from that agreement.

## Rebuild and compare

Use
[Longreach Qt](https://github.com/OpenKaryon/longreach-qt/tree/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31)
as the recipe reference for `make qt5-win-amd64 LICENSE_PROFILE=gpl-enabled`.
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

Build with `make build-win-amd64` as described in
[development](../../docs/developing.md). Check the private Studio and MAME link
maps, dynamically loaded dependencies and packaged notices. Check the generated
source index against downloads accessible without signing in, including
recursive dependencies. Demonstrate rebuilding and relinking the application
with a modified Qt from published inputs before approval.

## Target-specific checks

The Studio link command uses Core, Gui, Widgets, Svg, Concurrent and the Windows
platform plugin. Check the setup worker map separately. Its link line omits
Concurrent. Review image plugins, FreeType, HarfBuzz, PCRE2, PNG, JPEG, TIFF,
WebP, MinGW-w64 and GCC runtime notices. Include the CRT-free NSIS bootstrap,
YY-Thunks, Python 3.14.6 with OpenSSL 3.5.7, MAME and SDL build recipes and
corresponding source pins.

- Private VC100 `msvcr100.dll` (x64), version 10.00.40219.325, SHA-256
  `ae3cb6c6afba9a4aa5c85f66023c35338ca579b30326dd02918f9d55259503d5`. Match both
  the application and private setup assembly against the
  [pinned redistributable](../../tools/windows/inputs.lock.json).
- Separately document the xwin CRT 14.37.17.7 static libraries and Windows SDK
  10.0.26100 headers and import libraries used by the runtime build.
- The distributor must identify the applicable product, accepted license,
  accepting party and redistribution clause or REDIST entry for each input.
  Record covered files, editions and conditions. Retain private evidence
  separately. A file digest and the included EULA do not document this basis.

## Previous link map observations

Studio and the setup worker produce separate COFF maps. These maps identify
`qstring.o`, `qwindowsintegration.o`, `ftbase.o`, `pngread.o`, `deflate.o`,
`md4c.o`, `pcre2_compile.o` and `harfbuzz-buffer.o`. They can omit the
originating archive. Retain the matching Ninja link command for each executable
and resolve ambiguous members against the SDK archive before attributing them.
The MinGW-w64 startup objects in Studio do not identify the runtime used by the
separately built CPython modules.
