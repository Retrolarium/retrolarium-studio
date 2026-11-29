# Local display acceptance

`tools/gui_regression/run_displays.py` runs existing, hash-pinned GUI scenarios
on explicitly declared display profiles. ROMs, source ZIPs, projects,
screenshots, built ROMs and JSON/HTML evidence stay in local private folders.
The runner refuses CI and never creates or updates a ROM baseline.

This first display suite uses ten SMB1 JU cases: level movement, level settings,
world settings, graphics, metatiles, palettes, animations, screens, text and
music. This is display coverage for those cases, not a display rerun of all
catalog revisions or workflow scenarios. Demo and Playtest remain excluded.

## Profiles and checks

| Framebuffer | Scales                 |
| ----------- | ---------------------- |
| 1280 x 1024 | 100%, 125%             |
| 1920 x 1080 | 100%, 125%, 150%, 175% |
| 2560 x 1440 | 100%, 150%, 200%       |
| 3840 x 2160 | 100%, 150%, 200%, 250% |
| 7680 x 4320 | 100%, 200%, 400%       |

The native driver records the actual Qt platform, screen framebuffer, logical
work area and device pixel ratio. At initial exposure, modal dialogs and each
acceptance screenshot, the window frame must fit the work area and the fixed
shell controls must remain accessible. Existing library-card geometry checks,
semantic edit/Undo/Redo checks, save/reopen checks and exact output ROM hashes
also apply. A requested profile alone is not evidence: actual platform,
framebuffer and scale must match. Small fractional-scale rounding differences
are bounded explicitly.

Each profile/case gets a fresh isolated project. There are no automatic retries.
An initial window-layout failure blocks the other cases of that profile as
`NOT_RUN`; it does not turn them into passing or inapplicable cases. The summary
reports every selected case and distinguishes a selected subset from full matrix
acceptance. `full_matrix_pass` requires all sixteen profiles and all ten default
scenarios to pass.

## Linux

Install Qt/CMake and the ordinary build dependencies, plus `Xvfb`, `xauth`,
`xdpyinfo`, `openbox` and `xprop`. Build the visible QTest driver:

```sh
cmake -S . -B build/gui-native -DRETROLARIUM_BUILD_GUI_REGRESSION=ON
cmake --build build/gui-native --target retrolarium-gui-regression --parallel
python tools/gui_regression/run_displays.py \
    --backend x11 --roms /private/roms \
    --studio build/gui-native --kit ../retrolarium-kit \
    --source-archives /private/source-archives --out /private/display-runs
```

The runner owns a separate authenticated Xvfb/Openbox session per profile, uses
a private runtime directory and disables the X server TCP listener. It stops
only its own processes. The owner's desktop and display settings are untouched.
`QT_SCALE_FACTOR` is isolated to each child process and conflicting scale
overrides are removed.

This exercises real Qt widgets and builds, using software-rendered virtual
framebuffers. It does not prove GPU, Wayland, physical monitor behavior or
native changes of scale while moving a window between screens.

## macOS

Build the same opt-in CMake target using a native toolchain or the local
Longreach macOS SDK. The application and test driver are `.app` bundles with
`NSHighResolutionCapable` set. The runner prefers the current bundle over a
stale plain executable in the same build directory. Source runs need Python 3.11
or newer, the selected Core/Kit sources and the manifest-matched macOS assembler
payloads; Python 3 is preferred to the system Python 2.

Run against the logged-in user's actual Cocoa desktop. Select profiles whose
framebuffer matches that desktop, for example on a 1920 x 1080 VM:

```sh
python3 tools/gui_regression/run_displays.py \
    --backend native --profile fhd-100 --profile fhd-125 \
    --profile fhd-150 --profile fhd-175 \
    --roms /private/roms --studio build/gui-native \
    --kit ../retrolarium-kit --source-archives /private/source-archives \
    --out /private/mac-display-runs
```

The native backend does not resize the desktop or emulate another monitor. A VM
exposing only 1920 x 1080 cannot establish native 4K/8K or Retina-display
acceptance. Fractional Qt scaling on that desktop is useful layout coverage, but
is not proof of physical mixed-DPI monitor transitions. Check those transitions
separately on available real hardware.

The shell has a minimum client size of 960 x 540 logical pixels, leaving room
for window decorations on the smallest declared work areas. The kind rail keeps
each icon and label at its full size and scrolls when the available height is
short. The selected kind stays visible when the viewport changes. The driver
reveals a kind button through the scroll area before clicking it.

Typography is part of display acceptance: the native report records the body
font's CSS size, fractional point size and resolved logical pixel size. Qt Cocoa
uses a 72-dpi logical baseline, so its CSS-to-point conversion differs from the
96-dpi Windows/X11 baseline. A 13-pixel body font must resolve within one
logical pixel of its requested size; the previous 10-pixel Mac rendering fails
this contract. Kind buttons must also keep their minimum size and the selected
kind must remain visible. Ordinary display/font overrides outside these
controlled profiles are not reset globally.
