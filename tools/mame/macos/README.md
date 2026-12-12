# macOS MAME frame bridge

This profile builds the source pinned by `tools/mame/COMMIT` and the SDL archive
in `tools/windows/inputs.lock.json`. Both archives are checked by SHA-256 before
use. It applies `frame-bridge.patch` and copies the two BSD-licensed headers
beside MAME's Lua frontend. Upstream MAME's existing console drivers and the
game-specific Lua scripts remain the source of emulation and playtest setup.

## Build on Linux

Use the Longreach `qt5-macos-amd64-llvm21` SDK image. The RC development image
is `sha256:1a092d89547ddc4b598bdf1bf1a9aaf2c6035f3ff9bc3e172ddd6a03c2e84ea9`.
Download the two archives from the lock file into an input directory first,
keeping their locked filenames. From the Studio checkout:

```sh
docker volume create retrolarium-mame-macos
docker run --rm \
  --mount type=bind,source="$PWD",target=/studio,readonly \
  --mount type=bind,source=/absolute/inputs,target=/inputs,readonly \
  --mount type=bind,source=/absolute/output,target=/out \
  --mount type=volume,source=retrolarium-mame-macos,target=/build \
  --entrypoint python3 \
  qt5-macos-amd64-llvm21 \
  /studio/tools/mame/macos/build.py --jobs 2
```

The cache is dedicated generated build storage, never an installation or game
source directory. SDL is compiled with the SDK's Clang and packaged as a
versioned framework. MAME is cross-compiled with the same LLVM toolchain; no
macOS target program is executed by the build. `build.json` records archive,
patch/header and output hashes. The 10.13 deployment target is a build setting;
acceptance on a particular macOS version is a separate check.

Place `consoles` at `Contents/Resources/mame/consoles.exe`, `SDL2.framework` at
`Contents/Frameworks`, and include the emitted notices. The MAME rpath is
already relative to that layout. Sign the framework and helper, then the app;
record hashes of the signed package separately from unsigned build outputs.

## Frame transport and acceptance

Studio registers a random per-run Mach service. The patched Lua method copies
MAME's rendered RGB snapshot into an out-of-line Mach message. The bounded queue
drops frames when Qt is behind and never blocks the emulator. Qt copies an
accepted message into its own QImage, releases the mapping and paints its normal
Playtest surface. Palette/crop, input, Pause, Resume and Stop use the existing
control script. macOS does not receive `-attach_window` or the Windows
keyboard-provider option.

Use the bundled patched MAME; unpatched external binaries produce an explicit
missing-frame-bridge diagnostic. No screen recording permission, foreign NSView
attachment or separate game window is required.

For actual GUI acceptance the Aqua desktop must be unlocked. Keep it active for
the bounded run; an SSH session alone does not unlock it. The Mac local Playtest
scenario checks rendered frame bands/palette, forwarded arrow keys,
Pause/Resume, Stop, all 176 level RAM cells and edited/undo/redo/reopened ROM
hashes. It runs silently. ROMs and evidence remain local; protocol negative
checks and all security/race suites run only on GitHub.
