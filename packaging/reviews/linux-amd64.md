# linux-amd64 redistribution review

Pending owner review. The declared minimum is Linux x86_64; glibc >= 2.34;
GLIBCXX >= 3.4.30. See [shared build evidence](qualification.md) and
[the relink procedure](relink.md).

## SDK identity and control build

Image `sha256:0c95b6323e35faf5382f5c2df0c4e13fca0223171c63b80a9fc71df4f08bd86b`.
The
[Longreach recipe](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/docker/qt5/linux/Dockerfile)
uses `/opt/qt5-linux-amd64-llvm`. The
[toolchain file](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/cmake/qt5/toolchain-linux-lucid-llvm.cmake)
is installed at `/opt/llvm-runtime-lucid/toolchain.cmake`. The installed prefix
has 10,473 file or symlink paths and 266 static archives. Clean control rebuilt
266 static archives. 265 of 266 original archives match by path and SHA-256. The
full prefix path list and configuration summary match. All 39 Qt prefix archives
identified by member contributions to Studio match byte for byte. The sole
difference is `qml/QtWebView/libdeclarative_webview.a`. Its generated resource
contains a build-dependent timestamp. This plugin is absent from the application
links.

| Item                     | SHA-256                                                            |
| ------------------------ | ------------------------------------------------------------------ |
| Longreach build log      | `0161d2e4e7276415fc904e2f5c1339ccd708ace78eb58e1f9f17fae9cedf7851` |
| SDK export archive       | `cb69225d54c99bec5f54247fccb6410df60b074603260c4e045834f5ebd2e922` |
| Initial input label      | `1ca80c5919e5f99e96ffd56e075784eee586b1f70dc0cc608a81d625131101ea` |
| Final input label        | `1f6d1ec7cc86da7793967364ed3c0dce94696145dee171682fd8a9e6eaec1131` |
| Source toolchain         | `09f2cae101e5df446040f87095d0fdcc56efd9a0b67a5d4a0a7d5ffe8194d4da` |
| Installed toolchain      | `09f2cae101e5df446040f87095d0fdcc56efd9a0b67a5d4a0a7d5ffe8194d4da` |
| Configuration summary    | `6e7374cb9cd07799ca7d8818bb132e2ef11773dab4ef1389b868e1f2f76dfd1c` |
| Prefix path list         | `1562ee67f03b17dc549b916228c8175ecf1406fa36fcfb504b3e0be1e78795c2` |
| Static archive manifest  | `143d0dcb249e1ac5cf05df1ca00d3fc4ac8f8194a4989a201d25f62c06bc4838` |
| Control archive manifest | `dcf6fa072e6486606785aaea0e0d456790f84caf999651339bdbddd11de315ef` |

## Native linkage and redistribution

The package inventory covers 77 distinct native binaries at 78 paths, including
the private Python runtime and MAME.

The installed toolchain matches the Lucid LLVM recipe. The SDK targets a glibc
2.11 sysroot. The completed package has higher requirements. The release ABI
inventory reports GLIBC 2.34 from MAME and SDL, GLIBCXX 3.4.30 and CXXABI 1.3.13
from MAME. The DEB provides its own SDL 2 and Python libraries. Verify the
system SDL2_ttf provider on the baseline installations.

The map identifies Qt DBus, XcbQpa, GlxSupport, XkbCommonSupport and
WaylandClient. It also names qxcb, XCB GLX integration, qwayland-generic,
bradient, IVI, fullscreen, wl-shell and XDG shell plugins, the X11-XCB bridge,
XCB extension and compatibility archives, xkbcommon, wayland-dlopen, libc++,
libunwind, compiler-rt and libc_nonshared. The core libxcb, FreeType,
fontconfig, GL, X11, Xext, ICE, SM and C runtime are dynamic dependencies. The
Lucid recipe builds XCB compatibility directly. The old overlay image is not the
selected SDK.

MAME uses the SDL backend and the system C++ runtime. A debugqt object in the
MAME map does not establish a dependency on a shared Qt library. None appeared
in the native imports. The private Python 3.11.18 library includes the OpenSSL
3.5.10 version string. The bundled ncursesw reports 6.5.20240427. The CPython,
OpenSSL and ncurses downloads matched the pinned python-build-standalone source
inventory. See the
[POSIX source list](../../resources/licenses/posix-python/manifest.json) and
[X11 notices](../../resources/licenses/linux-x11/manifest.json).

Before release, verify the newly staged notices and perform installed-package
acceptance on Ubuntu 22.04 and Debian 12. The Karyo run does not replace those
baselines.

## Control hashes

With the RC epoch, the clean Studio build matched the installed executable byte
for byte. The separate GUI pair rendered identical 1334 x 1000 PNG files on
Karyo Linux.

| Item                                          | SHA-256                                                            |
| --------------------------------------------- | ------------------------------------------------------------------ |
| RetrolariumStudio-0.3.0-rc.15-linux-amd64.deb | `2e713069be476c0cbf579c6f8a6ccc2c88eb30bda9e2e05b7ea992b2e09ae394` |
| Original QtCore archive                       | `6a3c1fa638c3b05b29c100de803fc043c38c899c995af3cc43cc10716b6609c7` |
| Modified QtCore archive                       | `e59c47be39ff630051215968f9ef40aa1d6f097d35f7b30a31e374f6e7f14a3b` |
| Studio, RC.15                                 | `7f19679a4920aaa909a952a909ffb039a9093884db33358bd0c18358f6fb3498` |
| Studio, GUI control                           | `8e04b34d4182efc9738b719218f580cae05878025e0d09bf5302d229de81363c` |
| Studio, modified Qt                           | `b477ed625e481010037356e05207a880e68eefe09d5d9706be36362cc751bc49` |
| Studio, modified Qt with RC epoch             | `6968a6a229594ff83887b59c97cb6c3f16b406535aac54993881f5891dc88c18` |
| Karyo Linux PNG                               | `de571d2280839f571ceaf34628319f4e59febf164d1349e739a2c06eb1fa204a` |
