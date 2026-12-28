# Windows SDK headers and import libraries for x86 and x64

Pending distributor review.
[Windows SDK versions](https://learn.microsoft.com/en-us/windows/apps/windows-sdk/downloads)
provide context. The lock selects `Win11SDK_10.0.26100`, version `10.0.26100.18`
in the catalog below.

## Provenance

The [channel](../../../tools/windows/sdk-channel.json) identifies Visual Studio
17.14.37930.15. Its
[catalog](https://download.visualstudio.microsoft.com/download/pr/b56fea77-2133-4e37-9404-fb00a1e401b8/9dd1e539adfb60e19ec4c2f259efdd42ce0f3e6314a607d5d6fe9b1ca0f460d2/VisualStudio.vsman)
has SHA-256 `dc30f7245f09744e1feaa15f122a6971280e9b72dd1090ce829213510bea0372`.
A repeated anonymous download and both build inputs match the lock (17,957,816
bytes). The channel reports 30,443,528 bytes and
`9dd1e539adfb60e19ec4c2f259efdd42ce0f3e6314a607d5d6fe9b1ca0f460d2`. The wrapper
currently uses that second value for the xwin cache filename. It is not the
digest of the bytes we verified. Reconcile this channel entry and reproduce
resolution from an empty cache before approval.

Both builds used
[xwin 0.10.0](https://github.com/Jake-Shadle/xwin/releases/download/0.10.0/xwin-0.10.0-x86_64-unknown-linux-musl.tar.gz)
with archive SHA-256
`d870eb4b2f390878af6da1ccd3cf321d22fcb72720984853b4be732ae597fc88`.
[Preparation](../../../tools/windows/common.py) selects `10.0.26100` and
`14.37.17.7` for x86 and x86_64. The automatic license flag records a tool
invocation. It does not identify a licensee.

The RC.15 build logs show the xwin invocation for both targets. For each
architecture the creation time of the cache selected by the
[build recipe](../../../tools/build/win.py) matches the start of the
corresponding log to the second. The review used read-only mounts of both
download directories. All 36 x86 and 40 x64 files, excluding the catalog,
matched payload hashes in that catalog. The two sets contain 44 distinct
digests. The cache contents identify available inputs. The Python DLLs do not
have per-library link maps to establish which static objects they used.

| Target    | VSIX | MSI | CAB | Download manifest SHA-256                                          |
| --------- | ---- | --- | --- | ------------------------------------------------------------------ |
| win-i386  | 3    | 7   | 26  | `2bdda0ca0366876782caa82ef489b96f14607aba96084935f6641c7551e43239` |
| win-amd64 | 3    | 9   | 28  | `3ae7c99ddc0c3ad36a8cc414207112414949e0bd981bc12cc4a96b2bf23eb832` |

Recreate each manifest in `xwin-cache/dl` using
`find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum`, including the
cached catalog. Hash the LF output outside the directory. Preserve the resolved
list and capture runtime link maps with the next clean build.

The UCRT MSI belongs to `Microsoft.Windows.UniversalCRT.HeadersLibsSources.Msi`
version 10.0.26624.1. The other MSI files belong to `Win11SDK_10.0.26100`
version 10.0.26100.18. The table covers the union of the two MSI sets. The
download manifests include the CAB files.

| Catalog input                                                                                                                                                                                                                                                                                                        | SHA-256                                                            |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| [Windows SDK Desktop Headers x64-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20Desktop%20Headers%20x64-x86_en-us.msi)                                                   | `86b2ff056ac52d45cf66bed5989ec4093a495c3ff57de6bbf196ec44d93cbee0` |
| [Windows SDK Desktop Headers x86-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20Desktop%20Headers%20x86-x86_en-us.msi)                                                   | `a5eb35e4e836294000a72d92d18bb974de35441b1ba6ef6ff3e6a35fb39c702f` |
| [Windows SDK Desktop Libs x64-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20Desktop%20Libs%20x64-x86_en-us.msi)                                                         | `07b8711bd09a5d393b44acd893c5a4fb22fb5b209b537fe955d9e4eaa78e1cb5` |
| [Windows SDK Desktop Libs x86-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20Desktop%20Libs%20x86-x86_en-us.msi)                                                         | `7e3d84727585c1f492b6be7a90ad48fad82a1a4176835dcdfe6ecbcec57ebefe` |
| [Windows SDK OnecoreUap Headers x64-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20OnecoreUap%20Headers%20x64-x86_en-us.msi)                                             | `cb9a16e3f2ebd361a2f9203db795e321ef55f1149842f86e940ccef52c1e5fe2` |
| [Windows SDK OnecoreUap Headers x86-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20OnecoreUap%20Headers%20x86-x86_en-us.msi)                                             | `32592494e62b3dea15a0f1a66084dc2a3b06cb1ad06b9bcb3af2f8b3f69151da` |
| [Windows SDK for Windows Store Apps Headers OnecoreUap-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20for%20Windows%20Store%20Apps%20Headers%20OnecoreUap-x86_en-us.msi) | `000706c5007e2427b9b1b6ced1fa21851e17ee53434bdb9897aa46565d172eed` |
| [Windows SDK for Windows Store Apps Headers-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20for%20Windows%20Store%20Apps%20Headers-x86_en-us.msi)                         | `f03974f3b8ab3539b7242a8b97b2b75faf777685eb507c0bf26b5e45638e65e1` |
| [Windows SDK for Windows Store Apps Libs-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/8d9439fc-b60d-44e9-88b6-bae33b111f88/Win11Sdk/Sept2026Servicing26100/WindowsSDK261009457/Installers/Windows%20SDK%20for%20Windows%20Store%20Apps%20Libs-x86_en-us.msi)                               | `6e178ba010e8217ec34bedd636190e2b1eacc17c49029989a447b1a1cbc7ac72` |
| [Universal CRT Headers Libraries and Sources-x86_en-us.msi](https://download.visualstudio.microsoft.com/download/pr/fb762014-2a36-4840-8a24-7ff61d1ee019/975874342d151b32b3f4e0eac90db7c8/universal%20crt%20headers%20libraries%20and%20sources-x86_en-us.msi)                                                       | `54448641eef058318b540188245a62982f97ccc462c0c1c1cf3c6d771e26f214` |

## Installed output and decision

The [build wrapper](../../../tools/windows/msvc.py) resolves UCRT, shared, UM,
WinRT and C++/WinRT headers and architecture-specific library directories.
[The Python builder](../../../tools/windows/runtime.py) links Windows APIs
including Kernel32, Advapi32, Shell32, Ole32, Oleaut32 and User32. Neither ZIP
nor its equivalent installer payload includes standalone SDK headers, import
libraries, SDK installers or a private UCRT DLL. The
[principal output hashes](xwin-crt.md) identify consumers. Static runtime
material and header-generated code still require review.

Identify the accepting party, governing SDK terms for that exact acquisition and
applicable Distributable Code or REDIST entries, including the UCRT terms where
relevant. No covered standalone file list or grant has been established here. An
import of an OS DLL does not describe the rights to SDK-provided code. Do not
ship SDK files on that basis. If the owner cannot establish coverage, keep both
Windows publications blocked. An alternative header and import library set would
require porting the clang-cl builds and rechecking the ABI, compatibility layer,
setup and both minimum OS baselines.
