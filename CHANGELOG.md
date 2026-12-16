# Changelog

What each Retrolarium Studio release brings. `tools/release.py notes` takes the
section of the version it packages for the release description; add it before
packaging a release.

## 0.3.0 — Unreleased

- Keep the selected ASL locale valid while searching for message files through
  Unicode paths on Windows.

- Record the Longreach Qt revision for each SDK image. Check the macOS build
  host against the approved configuration before public packaging and again when
  generating release notes.

- Resolve relative ASL includes from Unicode working directories on Windows,
  including non-ASCII parent folders and assembler message paths.

- Check macOS deployment requirements across every binary slice, record the
  Linux libraries responsible for ABI requirements and keep private Python
  launches from leaving bytecode in installed directories.

- Avoid compressing the Windows installer payload twice and publish the verified
  files together from a fresh staging directory. Add opt-in installation timing.

- Bundle a pinned private Python runtime on Linux and publish one minimum-OS
  contract across package READMEs, provenance and release notes. Check every
  shipped ELF against the declared ABI and derive its Debian dependencies.

- Unified LLVM package commands for Windows x86/x64, Linux x64 and macOS x64,
  with Linux-hosted DEB/PKG packaging and canonical architecture names.

- Native CI uses Clang/ClangCL; retired the superseded GCC release path while
  retaining independent four-platform SDK qualification and payload checks.

- Build Windows x86 (XP SP3+) and x64 (7 SP1+) together through Linux LLVM,
  including Python/SSL, assemblers, MAME and the styled Qt installer. Keep
  per-target source identities, notices and pending SDK qualification explicit.

- Embed macOS MAME Playtest through a bounded frame bridge, with keyboard,
  Pause/Resume and Stop inside Studio. Build its patched MAME and SDL from
  pinned sources through the Longreach Qt SDK.

- Keep packaged Kit imports available to isolated Python. Verify complete MAME
  frames and rebuilt controls in GUI acceptance, and allow bounded source
  preparation time when reopening Alien Soldier.

- Prepare and verify one four-platform release set from the actual Windows
  archives/installers, Linux Debian package and macOS component package. Reject
  local acceptance markers explicitly and require independent per-SDK review
  evidence before public release notes.

- Require completed SDK reviews and clean coordinated sources on both sides of a
  public Windows LLVM build; local acceptance builds remain unqualified.

- Package only the selected host's Kit payloads and corresponding sources.
  Retain Windows x64, Windows x86 XP/Win7, Linux x64 and macOS x64 as planned
  release targets, subject to each host's runtime and redistribution gates.

- Guard Nuts & Milk metatile preview palette indexes and distinguish real Git
  checkouts from empty `.git` directories when placing private GUI reports.

- Refresh every translation catalog. Nuts & Milk's new interface is translated
  into Russian; other non-English languages currently use English fallback.

- Add Open build folder, a 960×540 minimum window with scrollable navigation and
  inspector panels, and larger macOS fonts. Retain checked project writes and
  process cleanup on XP/Win7 through optional-API fallbacks.

- Restore metatile saved-state markers and report invalid build artifact paths.
  Complete Russian Nuts & Milk messages and translate audio channel labels after
  language setup. Keep malformed palette and note metadata from crashing
  editors.

- Keep original game values and encoded ROM fragments out of public GUI recipes;
  derive edit preconditions from private projects and retain full reviewed image
  hashes. Bound runner cleanup and keep checkout reports under ignored build/.

- Require the coordinated Kit when packaging and creating release notes. Pin
  legacy Python build inputs to repository metadata, retain checks under -O,
  preserve combined source patches and quote Windows launcher arguments.

- Experimental: add local maintained-source editing for Nuts & Milk Japan,
  Kit-synthesized music preview and MAME stage Playtest. Public source download
  and permanent GUI baseline qualification remain pending.

- Reject document paths outside the project/game tree, including directory
  links, and recheck actual file paths before saving. Keep Kit-generated
  `.retrolarium/<revision>` projects compatible with sibling `hack/` documents.

- Offer ordinary project opening when Kit cannot identify a supplied ROM,
  preserving the actionable identification diagnostic. Coordinate Core and Kit
  build pins.

- Include a user README with exact source URLs and build instructions; verify
  the reviewed Qt attribution inventory and all required license texts. Explain
  Qt in About and remove additional application data only when selected.

- Close/reuse embedded emulator views asynchronously, retaining their model and
  session until shutdown. Preserve translations and improve SDK diagnostics.

- Correct the Windows loader configuration and exercise adjacent-DLL policy with
  a real positive control. Run synthetic SMB tests in public CI.

## 0.2.0

This release adds Alien Soldier (Japan and Europe) to the native Studio,
alongside Super Mario Bros., Castle Excellent / Castlequest, Solomon's Key,
Pac-Man, Doraemon and Flicky.

Alien Soldier offers stage maps and objects, tiles, metatiles, palettes, sprite
mappings and animations, screens, text, driver-based sound previews, and its
four attract demos. Edits retain each payload's original capacity. The source
acceptance baseline covers both unchanged ROM builds and the Japanese attract
sequence on a relocated build. Full-game replay and European runtime acceptance
require further checks.
