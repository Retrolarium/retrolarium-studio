# macos-amd64 redistribution review

Pending owner review. The declared minimum is macOS 10.13 (x86_64). See
[shared build evidence](qualification.md) and [the relink procedure](relink.md).

## SDK identity and control build

Image `sha256:fdce895655550b3c9fbe30f1dfd0254c6dca25be8c801447a4742ef4ca8108d4`.
The
[Longreach recipe](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/docker/qt5/macos/amd64/Dockerfile)
uses `/usr/local/Qt-5.15`. The
[toolchain file](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/cmake/qt5/toolchain-macos-amd64.cmake)
is installed at `/opt/longreach-llvm/cmake/toolchain.cmake`. The installed
prefix has 10,110 file or symlink paths and 238 static archives. Clean control
rebuilt 238 static archives. 2 of 238 original archives match by path and
SHA-256. The full prefix path list and configuration summary match.

The archive headers retain member timestamps. In comparison copies only, replace
the twelve-byte date field at offset 16 of every 60-byte ar member header,
including the symbol index, with ASCII `0` and eleven spaces. Preserve member
order, names, padding and all payloads. With only this adjustment, 236 of 238
archives match, covering 6,419 members including archive indexes. All 30
archives that contributed objects to Studio match in that comparison. Two
unlinked archives also contain timestamps in generated resources. Seven dates
differ in `lib/libQt5DataVisualization.a` (`qrc_engine.o`) and one in
`qml/QtWebView/libdeclarative_webview.a` (`qrc_qmake_QtWebView.o`). Those dates
account for the remaining byte differences.

As a separate check, replay the RC epoch link with all 32 distinct Qt archive
paths redirected to unmodified control archives, including Concurrent and DBus.
Keep CMake's compiled plugin import objects. The resulting executable matched
RC.15 byte for byte. The baseline and control links both emitted weak symbol
visibility warnings.

| Item                          | SHA-256                                                            |
| ----------------------------- | ------------------------------------------------------------------ |
| Longreach build log           | `8ce8c39844e57e2da4dd3d418043cb50e879638712b54d19674923779a9ed08d` |
| SDK export archive            | `9d419acb0706b29032c2bea141353faf9c4a017cb1a2ee3ccfa504f8b93911bb` |
| Initial input label           | `3d0789dc2f7ef3152e8aceef1774ab355f8521bcb61e9d52db2f57c11c6b6e37` |
| Final input label             | `65a29984e8e0b3fd049735222654a8e72496c7693158fe1c782a80acd8cdb081` |
| Source toolchain              | `3f52e1e845953764b7bd979c75f5fa8c3835deaee6bcdde48e931d1911f4aaa4` |
| Installed toolchain           | `30e5dea398b18d340ffee2543a7455930de8454362881cc48aeb8807224a0185` |
| Configuration summary         | `5bb832750000d9d205f1d3d3bd553eeb396d36b0c562cd66969cc713265ccbf2` |
| Prefix path list              | `439c9cd4a03ba011a33b18b09885af20a6ff422e19dd68c88476e26de947470d` |
| Static archive manifest       | `72e129ea6fcd1f8754c4d4066e80f0b157ae918ae2ab79822cae7467f24d8939` |
| Control archive manifest      | `e14694abf82a760eb923198d90042074b74ae4ed8fd94a711c568fa2db3c79ae` |
| Original with ar dates zeroed | `9bbbb45cd324c8768a8c98cf093e3708c7ec1735bd2d2e50a9c23d1762958f2b` |
| Control with ar dates zeroed  | `b5c079ec426d2434597879673358dd56a169430532190059ab5a09a3b139225d` |

## Native linkage and redistribution

The package inventory covers 87 distinct native binaries at 88 paths, including
the private Python runtime and MAME.

The image contains the MacOSX11.3 SDK. The Longreach Dockerfile appends the
emulated TLS and force-load flags to the source toolchain. Replaying that append
reproduces the installed toolchain SHA-256. Studio overrides the Qt SDK
deployment default with 10.13. The package reader recorded 88 Mach-O slices and
a maximum minimum OS of 10.13, reached by the SDL2 framework.

The map identifies PrintSupport, Cocoa integration and style, macOS HEIF and
JPEG 2000, Cocoa printer support, FreeType, libc++, compiler-rt and the
Longreach snow TLS objects emutls.o and cxa_thread_atexit.o. DBus occurs on the
link line without a named member. Studio imports Apple frameworks, libSystem,
libcups and libz. The bundled SDL2 framework is referenced by MAME. The MAME map
also includes PortAudio, PortMidi and libc++.

The private python.org 3.11.9 framework has been reduced to x86_64 and
relocated. The OpenSSL 3.0.13 archive matches the checksum in CPython's
Mac/BuildScript/build-installer.py and the libcrypto version string matches. The
installer RTF and Python license remain separate from the
[added OpenSSL notice](../../resources/licenses/posix-python/manifest.json).

RC.15 was cross-built on a Windows Docker host. It cannot serve as the public
Mac-host record. Leave build_host null until the owner documents the actual
host, SDK terms and approval. Repeat package and Playtest acceptance on macOS
10.13.6 and Ventura with the public build.

## Control hashes

With the RC epoch, the clean Studio build matched the installed executable byte
for byte. The separate GUI pair rendered identical 1280 x 960 PNG files on
Ventura 13.7.8.

| Item                                          | SHA-256                                                            |
| --------------------------------------------- | ------------------------------------------------------------------ |
| RetrolariumStudio-0.3.0-rc.15-macos-amd64.pkg | `03177068ea28bc3038f196f69fccf9b92f36e6978439b5c0852f0d5c94e68166` |
| Original QtCore archive                       | `b63bf366239bf60072a8be96e88e0e84e68da8f11761b4945171183c1ab03d9c` |
| Modified QtCore archive                       | `02ec5f255f34c7716f7bcaf20e824912baef74f9ab598147aa1206b7aa4fc983` |
| Studio, RC.15                                 | `54b1eddbd7016aa3250c62cfd79a1bf636da7231877e23536a9e9bde7059a7d8` |
| Studio, GUI control                           | `139a3615c5d5d843f2e646976c5558f267e97db918551238b771457df056d4ae` |
| Studio, modified Qt                           | `1f495c6f5cee7582f4b3d0891e7780457f3e1a658344ee4d3856a21fce7e9a2b` |
| Studio, modified Qt with RC epoch             | `018ddaad1f8deb7fe8c7eafbea99f084668091075554655579751f448c9103b0` |
| Ventura 13.7.8 PNG                            | `42a8c4a64c33424b426aa9ff60da88d9d937d43e18619c2204f4d868bbd573f7` |
