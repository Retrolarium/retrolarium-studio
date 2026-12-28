# Third-party components

Retrolarium Studio itself is under `GPL-3.0-or-later` (`LICENSE`). The platform
packages also carry the components below, each under its own license. Paths are
relative to the installation folder (macOS: `Contents/Resources` for runtime
resources and notices). Components vary by the selected build profile.

| Component                                                                                                            | License                                                                                | Text in the package                                                                                                   |
| -------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Qt 5.15 (linked statically)                                                                                          | LGPL-3.0                                                                               | `licenses/Qt-LGPL-3.0.txt`, with `LICENSE.txt` (GPL-3.0)                                                              |
| Libraries Qt builds into the studio: zlib, libpng, libjpeg-turbo, PCRE2, FreeType, HarfBuzz, double-conversion, md4c | zlib, libpng, IJG/BSD-3-Clause, BSD-3-Clause, FreeType License, MIT, BSD-3-Clause, MIT | `licenses/qt-3rdparty/`                                                                                               |
| Microsoft VC++ 2010 CRT (private runtime, LLVM Windows profiles)                                                     | Microsoft redistributable license                                                      | `licenses/Microsoft-VC2010-EULA.rtf`                                                                                  |
| GCC stack-probe entry object (LLVM Windows SDK input)                                                                | GPL-3.0-or-later with GCC Runtime Library Exception 3.1                                | `licenses/windows-llvm/`                                                                                              |
| LLVM libc++, libc++abi, libunwind and compiler-rt (LLVM SDK profiles)                                                | Apache-2.0 with LLVM exceptions and bundled notices                                    | `licenses/llvm-runtime/`                                                                                              |
| Qt TIFF and WebP image plugins (LLVM SDK profiles)                                                                   | libtiff, BSD-3-Clause and WebP patent grant                                            | `licenses/qt-llvm-extra/`                                                                                             |
| SDL 2 (MAME platform support)                                                                                        | zlib                                                                                   | `licenses/runtime/sdl-source/LICENSE.txt` (Windows LLVM), or the MAME/SDL notice directory named in `BUILD-INFO.json` |
| MinGW-w64 runtime and winpthreads (Windows, linked statically)                                                       | ZPL-2.1, MIT and others                                                                | `licenses/mingw-w64-runtime.txt`, `licenses/windows-llvm/`                                                            |
| ymfm (in `tools/retrolarium-ymfm-renderer.exe`)                                                                      | BSD-3-Clause                                                                           | `licenses/ymfm-BSD-3-Clause.txt`                                                                                      |
| Barlow, Barlow Condensed fonts                                                                                       | SIL OFL 1.1                                                                            | `licenses/OFL-Barlow.txt`                                                                                             |
| IBM Plex fonts                                                                                                       | SIL OFL 1.1                                                                            | `licenses/OFL-IBMPlex.txt`                                                                                            |
| Retrolarium Kit                                                                                                      | GPL-3.0-or-later                                                                       | `LICENSE.txt`                                                                                                         |
| AS macro assembler (in the kit)                                                                                      | GPL-2.0-or-later                                                                       | `kit/retrolarium_kit/core/toolchains/licenses/AS-GPL-2.0.txt`                                                         |
| cc65 (in the kit)                                                                                                    | zlib                                                                                   | `kit/retrolarium_kit/core/toolchains/licenses/cc65-Zlib.txt`                                                          |
| p2bin (in the kit)                                                                                                   | ISC                                                                                    | `kit/retrolarium_kit/core/toolchains/licenses/p2bin-ISC.txt`                                                          |
| OpenDiskSysROM (in the kit)                                                                                          | LGPL-3.0                                                                               | `kit/retrolarium_kit/core/opendisksys/LICENSE-LGPL-3.0.txt`                                                           |
| Python (private runtime on every platform)                                                                           | PSF License                                                                            | `python/LICENSE.txt`                                                                                                  |
| python-build-standalone dependencies (Linux)                                                                         | Individual upstream licenses                                                           | `python/licenses/LICENSE*`, `python/licenses/python-licenses.rst`                                                     |
| MAME and the libraries built into it                                                                                 | GPL-2.0-or-later; the libraries under their own licenses                               | `mame/COPYING`, `mame/legal/`                                                                                         |

Portions of this software are copyright © The FreeType Project
(https://freetype.org). All rights reserved.

Linux Python is the hash-pinned `install_only` distribution of
[python-build-standalone](https://github.com/astral-sh/python-build-standalone).
Its source archive from the same upstream release supplies the dependency
notices omitted by `install_only`. The package retains a conservative set of
these notices, including optional components removed from the runtime. Exact
archive URLs, hashes and Python version are recorded in `BUILD-INFO.json`.

The package holds no game ROMs and no console BIOS dump: the studio downloads
game disassemblies. Famicom Disk System games play on OpenDiskSysROM, a free
re-implementation of the Disk System BIOS. Its source is at
https://github.com/RetrolariumLab/OpenDiskSysROM, and
`kit/retrolarium_kit/core/opendisksys/manifest.json` names the commit the image
was built from. A user may still install their own console's BIOS, which MAME
then prefers.

MAME uses the upstream source commit `c662f9ca1900ed7462dc4fe8d338a98e8e4ce3c3`,
with only the NES, Vs. System, SNES and Mega Drive drivers. The LLVM Linux
recipe builds this source unchanged. The LLVM Windows recipe in `tools/windows/`
applies the recorded compatibility patches for legacy Windows. The macOS recipe
in `tools/mame/macos/` applies `frame-bridge.patch` and its BSD-licensed
headers, adding a Lua method that sends rendered RGB frames to Studio through a
private Mach channel. It does not contain game code or assets. Packaged source
locks, patch hashes and `BUILD-INFO.json` identify the selected recipe; do not
describe these patched builds as unchanged upstream binaries.

The Vs. System palette ROM MAME loads for Vs. Super Mario Bros. is written by
the kit from the RP2C04-0004 colour table the NESdev wiki publishes; it is no
dump. `BUILD-INFO.json` names the Studio, Kit and Core source identities, SDK
image, and component recipes used for the package.

Since Qt is linked statically, the LGPL lets you relink the studio with a
modified Qt: the studio's complete source is public under the GPL, and
`README.txt` names the exact corresponding sources and build instructions. The
packaged Qt is Qt 5.15.19 built by
[Longreach Qt](https://github.com/OpenKaryon/longreach-qt) at the source
identity recorded by the package, whose `patches/qt5` holds every change made to
Qt, under Qt's own licence.

The reviewed Qt notice inventory is `licenses/qt-3rdparty/manifest.json`. It
covers runtime sources in Core, Gui, Widgets, Svg, Concurrent and D-Bus,
including the platform code and Wayland protocol attributions. LLVM image-format
plugins are covered separately by `licenses/qt-llvm-extra/manifest.json`; their
notices are extracted from the same pinned Qt source archive. It retains a
conservative superset of optional and platform-specific source notices; not
every listed component is linked into the final Windows executable. In addition
to the libraries above, it includes Unicode data, Public Suffix List (MPL-2.0),
CJK/TSCII codecs, TinyCBOR, hash implementations, easing, raster/scaling and
font helper code, WebGradients, Wintab and XSVG. The manifest gives each
notice's license, source path and hash.

The macOS Python framework includes OpenSSL 3.0.13. Its Apache 2.0 text is in
`licenses/posix-python/OpenSSL-3.0.13-LICENSE.txt`. The adjacent manifest lists
sources for both POSIX Python runtimes. See also `python/Installer-LICENSE.rtf`
on macOS and `python/licenses/` on Linux.

On Linux the static XCB extension wrappers, utility libraries, protocol input
and xkbcommon have notices and source hashes in
`licenses/linux-x11/manifest.json`. Longreach supplies the XCB compatibility and
X11-XCB bridge code under `scripts/build/qt5-lucid` and the Wayland loader under
`scripts/build/dlopen` at the pinned revision. Copyright (C) 2026
[OpenKaryon/longreach-qt](https://github.com/OpenKaryon/longreach-qt/tree/0fd6e6f3ae0b53de692e0734ae50f13c20c42b31/scripts/build).
See the individual source headers for authorship and license identifiers and the
included GPL and LGPL texts.

The complete corresponding Qt sources, including the Public Suffix List copy,
are in the Qt source archive linked in `README.txt`. This package includes its
exact SHA-256 and the Longreach build recipe/patch reference. Missing required
license files stop packaging and release verification.
