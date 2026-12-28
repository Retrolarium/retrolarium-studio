# win-i386 redistribution review

Pending owner review. The declared minimum is Windows XP SP3 (x86). See
[shared build evidence](qualification.md) and [the relink procedure](relink.md).

## SDK identity and control build

Image `sha256:e11f51b2bc2d680e2f101fd20ba25d8b3eb0960b7878f975f4832276f940756a`.
The
[Longreach recipe](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/docker/qt5/windows/Dockerfile)
uses `/opt/qt5-win-i386-llvm`. The
[toolchain file](https://github.com/OpenKaryon/longreach-qt/blob/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/cmake/qt5/toolchain-win-i386-llvm.cmake)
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
| Longreach build log      | `321244b3f78ae83f17876976bf037fa3ea3687ddc533e5c8b9f806c1e60966a0` |
| SDK export archive       | `d27f960e59c6763b64e5dc2b49c5cb4fa39f4e3735e6c6dd13bb2689d2c92bc2` |
| Initial input label      | `5928161cb278b5118d6a9d47d050e42221190d8c03ad5ee29b8f865807a1719e` |
| Final input label        | `5928161cb278b5118d6a9d47d050e42221190d8c03ad5ee29b8f865807a1719e` |
| Source toolchain         | `4579347156c580ece052a3cdf21d096ee14e93208cb2abbbfd9d9271fd0bf8d9` |
| Installed toolchain      | `4579347156c580ece052a3cdf21d096ee14e93208cb2abbbfd9d9271fd0bf8d9` |
| Configuration summary    | `4534201b0b7dcae787963416d5618ac21727f4f99ef4436ae5c32d3123f6feb5` |
| Prefix path list         | `31bf857746e8aa86434808aab5ba2893ad560c44590b310cd4c3bd40c07450e1` |
| Static archive manifest  | `c746628ad4a7d2165a8fffd0ed0305fea539019dacadc0aa5e479526b7987916` |
| Control archive manifest | `0a269607814826a3774c46e7e2e95fe19a9f4a0ff19ab16b703bb44ca5957b36` |

## Native linkage and redistribution

The package inventory covers 39 distinct native binaries at 48 paths, including
the extracted setup worker and NSIS bootstrap.

The SDK toolchain targets i686 MinGW. The shipped Studio, setup worker and
console emulator are PE32. The control linker loaded compiler-rt i386 builtins
including division helpers and the alloca probe. The separate GCC stack probe is
present too. Studio imports PSAPI as well as the common Windows libraries.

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
[private VC100 runtime](microsoft/vc100-x86.md),
[static CRT](microsoft/xwin-crt.md) and [Windows SDK](microsoft/windows-sdk.md)
dossiers. The catalog byte hash matches the release lock. Its channel metadata
differs. All files in the download cache match entries in the locked catalog.
Resolve the channel metadata discrepancy before approval.

## Control hashes

With the RC epoch, the clean Studio build and setup worker both matched their
original native binaries byte for byte. The separate GUI pair rendered identical
1280 x 960 PNG files on XP SP3. Setup hashes refer to the unwrapped native
worker before embedding the application payload. The modified worker was linked
and inspected only.

| Item                                             | SHA-256                                                            |
| ------------------------------------------------ | ------------------------------------------------------------------ |
| RetrolariumStudio-0.3.0-rc.15-win-i386.zip       | `05ffa63af0a8b8aed4674b4767168ea0d81ad2a9e4592b45b4d76d3f36ce6777` |
| RetrolariumStudio-0.3.0-rc.15-win-i386-setup.exe | `6fe1da6719bb9266dfb5c87cae386b456c19e6b3a7148b1b78f6c73ac0a9683c` |
| Original QtCore archive                          | `ef7d707427a80efa0e6a7f5ffa7f7e9df5c8c2f30ae91a48c1ca8c78d7904f92` |
| Modified QtCore archive                          | `a12ac7f9363b9927bfcc5f0c9fe8118d7004ca1da8124d7e6212181998e63f6d` |
| Studio, RC.15                                    | `5678306ecba03a8efa9bf8e9b35eb6d4359283c5eabb50289ddb53aa8be0497d` |
| Studio, GUI control                              | `8df3128e658c8d64357e7d5c9ca512ab32a9bfdced2c73bab2355f2d59afde5d` |
| Studio, modified Qt                              | `83304e5bde3f3ce39d4154cc39f0c932fb627d86a51857f6561e0df9ac953eca` |
| Studio, modified Qt with RC epoch                | `08cda8b410f9dba96a5a52aee5016b46b198852dd85614100f1af2b7c18f97e3` |
| Setup worker, RC.15                              | `29128598a1c435a7a73ccce2b30b787bba3a97e9195bd0e61850d14601239e9b` |
| Setup worker, control                            | `b95c98c7a3395b4eb54084507a16c076715c818170da019de07e4adf89ec72be` |
| Setup worker, modified Qt                        | `eea8c4f4abeb76b55e4b30f26c3f8f8803874cfb519eb48600ef6f301c94e9de` |
| Setup worker, modified Qt with RC epoch          | `4cc1fe02ef5314586ab4fff583028d810d78347708eb0a14e5970ba868e3a5cf` |
| XP SP3 PNG                                       | `7c5505356b5eef50bb6260ad65d6077aea2f23450febf15259cb48163f5fdde0` |
