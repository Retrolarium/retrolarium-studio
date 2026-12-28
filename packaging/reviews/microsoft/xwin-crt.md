# VC 14.37 static runtime inputs for both Windows targets

Pending distributor review. See also [Windows SDK](windows-sdk.md),
[VC100 x86](vc100-x86.md) and [VC100 x64](vc100-x64.md).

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

The resolved inputs include the 14.37.32822 base headers and 14.37.32826 Desktop
and Store packages. The [Windows SDK review](windows-sdk.md) covers the separate
UCRT input.

| Catalog input                                                                                                                                                                                                                                                        | SHA-256                                                            |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| [Microsoft.VC.14.37.17.7.CRT.Headers.base.vsix](https://download.visualstudio.microsoft.com/download/pr/d20d6abb-e5de-4a09-ad32-653cf6018975/7ee45c7ad2768696538d31339d81145b74d1b486ae5ced84590d9a69f71b719a/Microsoft.VC.14.37.17.7.CRT.Headers.base.vsix)         | `7ee45c7ad2768696538d31339d81145b74d1b486ae5ced84590d9a69f71b719a` |
| [Microsoft.VC.14.37.17.7.CRT.x64.Desktop.base.vsix](https://download.visualstudio.microsoft.com/download/pr/47b236ad-5505-4752-9d2b-5cf9795528bc/0a257ee75544fcaa727d8a8963c3bb53746044c9119c0255f66c3520db2d32c9/Microsoft.VC.14.37.17.7.CRT.x64.Desktop.base.vsix) | `0a257ee75544fcaa727d8a8963c3bb53746044c9119c0255f66c3520db2d32c9` |
| [Microsoft.VC.14.37.17.7.CRT.x64.Store.base.vsix](https://download.visualstudio.microsoft.com/download/pr/47b236ad-5505-4752-9d2b-5cf9795528bc/f2ccd38a0654666c81a16cbb30c5244968539d9db458309e8c5d5c43bd8564ab/Microsoft.VC.14.37.17.7.CRT.x64.Store.base.vsix)     | `f2ccd38a0654666c81a16cbb30c5244968539d9db458309e8c5d5c43bd8564ab` |
| [Microsoft.VC.14.37.17.7.CRT.x86.Desktop.base.vsix](https://download.visualstudio.microsoft.com/download/pr/47b236ad-5505-4752-9d2b-5cf9795528bc/3d0ca7b1292f666b28268b590c94230e300473996ebcfb0abad683e96930ff32/Microsoft.VC.14.37.17.7.CRT.x86.Desktop.base.vsix) | `3d0ca7b1292f666b28268b590c94230e300473996ebcfb0abad683e96930ff32` |
| [Microsoft.VC.14.37.17.7.CRT.x86.Store.base.vsix](https://download.visualstudio.microsoft.com/download/pr/47b236ad-5505-4752-9d2b-5cf9795528bc/b4a900fafaa50379366c0f392283f971cbaad4d624740587d0d0872b029f49fb/Microsoft.VC.14.37.17.7.CRT.x86.Store.base.vsix)     | `b4a900fafaa50379366c0f392283f971cbaad4d624740587d0d0872b029f49fb` |

## Installed output

[The LLVM runtime builder](../../../tools/windows/msvc.py) selects `/MT`,
clang-cl and lld-link. The trace covers the Python 3.14.6 runtime and extension
build, OpenSSL 3.5.7 and the compatibility bridge. Keep the separately supplied
libffi binary distinct. No standalone static archives, `vcruntime140.dll` or
`ucrtbase.dll` were present. This cannot identify individual static objects.
Representative RC.15 consumer and dependency hashes follow. The setup payload
matches the portable files.

| Target    | Installed path              | SHA-256                                                            |
| --------- | --------------------------- | ------------------------------------------------------------------ |
| win-i386  | `mame/retrolarium_yy.dll`   | `a0d395b1e2a8df4d853048648fc5472f08839aa93d5583c6df265c77a83431c9` |
| win-i386  | `python/DLLs/_ssl.pyd`      | `4f21c461991ccc0e75aa1d12bbed79cebc629ccf6d3df6226f55d5deaee7b09e` |
| win-i386  | `python/DLLs/libffi-8.dll`  | `0d146a0d4a7ef1f56af7d24a5f5d3b5cd5cf942050a60b64e26d6104bf760534` |
| win-i386  | `python/DLLs/sqlite3.dll`   | `327f7de819e5cc237abd99710aeff9c23275a28b7b67b0f690845dc41aa16b7c` |
| win-i386  | `python/python.exe`         | `636e5efbf899dfd9545a42a0650ca8b11312051f5726c419f031ae03f0a3a219` |
| win-i386  | `python/python314.dll`      | `94ff85f77b66f3642c74286935e662c91b165c7222c4044bae8af597693f9d23` |
| win-i386  | `python/retrolarium_yy.dll` | `a0d395b1e2a8df4d853048648fc5472f08839aa93d5583c6df265c77a83431c9` |
| win-amd64 | `mame/retrolarium_yy.dll`   | `a82105a4fd4b1dc1e006a93362631b8b30cd451b8c2bd533aabf152f5280745a` |
| win-amd64 | `python/DLLs/_ssl.pyd`      | `1f8496d224a979f01c325a18440f0e6a65dd976aa1d96e44c9884d50d44dd1f7` |
| win-amd64 | `python/DLLs/libffi-8.dll`  | `30ed4ab48963ae4e8551466021778ed55e5571e047105f8c93222bf658442962` |
| win-amd64 | `python/DLLs/sqlite3.dll`   | `836397d2e49f4c6c03dd29e7be774dc50ad96b53e6f729100bcac1d4ff67d474` |
| win-amd64 | `python/python.exe`         | `5b7234ed9a1c2d3633f6d3cb557b0918d270407f785291bdcbb594e504b588a4` |
| win-amd64 | `python/python314.dll`      | `2a789b6a6225521b40968b511c181b1b4ea35818afd888d8e6fcac8b1b92ebc6` |
| win-amd64 | `python/retrolarium_yy.dll` | `a82105a4fd4b1dc1e006a93362631b8b30cd451b8c2bd533aabf152f5280745a` |

## Decision needed

Check the distributor's product edition, applicable
[Visual Studio license](https://visualstudio.microsoft.com/license-terms/) and
Distributable Code conditions for static object code linked using LLVM. The
[2022 REDIST list](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution)
lists files subject to product terms. Do not extrapolate permission for an
unmodified redistributable DLL to this route. No accepted edition or applicable
grant has been evidenced. Keep private records separate and block publication
pending confirmation. A fallback would port the runtime and its extensions to
another CRT, then repeat ABI, Python, Kit and OS qualification. This affects
both Windows packages, independently of VC100.
