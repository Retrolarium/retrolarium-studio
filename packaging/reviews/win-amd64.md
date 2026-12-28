# win-amd64 redistribution review

Pending owner review. The declared minimum is Windows 7 SP1 (x64). See
[shared build evidence](qualification.md) and [the relink procedure](relink.md).

## SDK identity and control build

Image `sha256:1ef9eaf4a0354fc50637960a6100477e366a170ebf45ec6ea41a3317620b0f71`.
The
[Longreach recipe](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/docker/qt5/windows/Dockerfile)
uses `/opt/qt5-win-amd64-llvm`. The
[toolchain file](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/cmake/qt5/toolchain-win-amd64-llvm.cmake)
is installed at `/opt/llvm-runtime-xp/toolchain.cmake`. The installed prefix has
9,970 file or symlink paths and 235 static archives. Clean control rebuilt 235
static archives. 234 of 235 original archives match by path and SHA-256. The
full prefix path list and configuration summary match. All 25 Qt prefix archives
identified by member contributions to Studio or its setup worker match byte for
byte. The sole difference is `qml/QtWebView/libdeclarative_webview.a`. Its
generated resource contains a build-dependent timestamp and the corresponding
COFF section checksum changes. This plugin is absent from the application links.

| Item                     | SHA-256                                                            |
| ------------------------ | ------------------------------------------------------------------ |
| Longreach build log      | `7438c1f66fbf3cafde50398b15a58d295d9e30b427f1f685f7d6abdd5c69ae18` |
| SDK export archive       | `fc9289990bcf8b1e9fd5010a4688b153f8f017f16714a30d7931939bd17f82ed` |
| Initial input label      | `f2e04e18daa65f7acecfc2d939fdecabf8805176696970da66bc2b909cac08cb` |
| Final input label        | `f2e04e18daa65f7acecfc2d939fdecabf8805176696970da66bc2b909cac08cb` |
| Source toolchain         | `f86ee76b68f3501afdefb55f3a1c2d86e90b728eea0978971d037eca88d21f27` |
| Installed toolchain      | `f86ee76b68f3501afdefb55f3a1c2d86e90b728eea0978971d037eca88d21f27` |
| Configuration summary    | `479eac639d87b85b74461276bbdc98d4065fb049e3f2a65a69749dea816ee5a3` |
| Prefix path list         | `31bf857746e8aa86434808aab5ba2893ad560c44590b310cd4c3bd40c07450e1` |
| Static archive manifest  | `9f07e0c76a43b01bd69c5169eb0685453150abcd8cbd53381e9228fdaa1e8deb` |
| Control archive manifest | `307c7f6dc31c477bd5a41b492af46c108b8c6b917b67f571fa18c7c9c4d5f18f` |

## Native linkage and redistribution

The package inventory covers 39 distinct native binaries at 48 paths, including
the extracted setup worker and NSIS bootstrap.

The SDK toolchain targets x86_64 MinGW. The shipped Studio, setup worker and
console emulator are PE32+. The control linker read the GCC stack probe. No
compiler-rt builtins archive member was confirmed for Studio by the verbose
trace. Studio does not import PSAPI directly. Its source build sets WINVER and
\_WIN32_WINNT to 0x0601 for the Windows 7 target.

The Windows Studio and setup maps are separate. LLD's verbose COFF traces for
the relink resolve archive ownership where the maps list only object names. Both
programs use the Windows and Vista style plugins, Qt event dispatcher, font
database, theme and UI automation support, FreeType, libc++, libunwind, MinGW
startup and runtime objects. The Longreach Dockerfile selects MinGW-w64 5.0.3-1
and takes \_chkstk_ms.o from GCC 7.3.0-11ubuntu1+20.2build1. Keep the
[Windows LLVM notices](../../resources/licenses/windows-llvm/manifest.json).

The MAME map includes SDL objects and the NES, SNES and Mega Drive console
drivers. The ZIP also provides the private VC100 runtime and YY-Thunks bridge.
The NSIS bootstrap, its extracted Qt worker and the clang-cl Python 3.14.6
runtime with OpenSSL 3.5.7 have different dependencies. Verify them separately.
Import tables alone do not identify the static CRT contributors.

The owner must resolve three separate inputs before redistribution. See the
[private VC100 runtime](microsoft/vc100-x64.md),
[static CRT](microsoft/xwin-crt.md) and [Windows SDK](microsoft/windows-sdk.md)
dossiers. The catalog byte hash matches the release lock. Its channel metadata
differs. All files in the download cache match entries in the locked catalog.
Resolve the channel metadata discrepancy before approval.

## Control hashes

With the RC epoch, the clean Studio build and setup worker both matched their
original native binaries byte for byte. The separate GUI pair rendered identical
1280 x 960 PNG files on Windows 7 SP1. Setup hashes refer to the unwrapped
native worker before embedding the application payload. The modified worker was
linked and inspected only.

| Item                                              | SHA-256                                                            |
| ------------------------------------------------- | ------------------------------------------------------------------ |
| RetrolariumStudio-0.3.0-rc.15-win-amd64.zip       | `ddcb8bd60025d1da31b871605546c6059b7688bfc6b415e07ff97c63e224faf4` |
| RetrolariumStudio-0.3.0-rc.15-win-amd64-setup.exe | `7b427ce0a05cb9e8b2137b4324fe7810459147ac97482ebc72f18f7f8d2acda9` |
| Original QtCore archive                           | `e1063aff8d5bb751895d76b90ec68ce865213ee9df2e87f2b596c0baa17ab2d4` |
| Modified QtCore archive                           | `1cd4ffd0125081798bd1f98a6c25b20281e46878993f19133fbeb3f5a8608f1e` |
| Studio, RC.15                                     | `8278f7361497ca96876618f4d58fccb49febd0f277ce62f39aab1b1e62517429` |
| Studio, GUI control                               | `f7a9c02ea0271fac209250bb1576ddd88df4951195f45bbfdcb28e7d9c98ef0e` |
| Studio, modified Qt                               | `638639e373db9c543b2d7ec12a3f7e4c8e6c52e2bdc935de91806e4dcdb94513` |
| Studio, modified Qt with RC epoch                 | `30f3b6427b81a0ecd569298889642a046c6617b043dab4aa24273d8342d47c88` |
| Setup worker, RC.15                               | `99d73d6e7bf7a03421c7ced2ebf61c1ff460f7562a60a4f21a3469bf9879bb9b` |
| Setup worker, control                             | `71b2687a8ff7346bd38c1d6a61c64ef5bb26e9ce0abe1bf36c4c7c650a920426` |
| Setup worker, modified Qt                         | `ee7707540765cb6089eaa95a50f34031180b443950939949765bcc5becd08699` |
| Setup worker, modified Qt with RC epoch           | `c0221aca3440d541e189285ee1142ce8280b41a1943b23dbb40c3a326f1b8b65` |
| Windows 7 SP1 PNG                                 | `6831a4736a72e37caa7a52dd13759f6838eaf5631017b53bf111aad6a47896a0` |
