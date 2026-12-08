# Changelog

What each Retrolarium Studio release brings. `tools/release.py notes` takes the
section of the version it packages for the release description; add it before
packaging a release.

## Unreleased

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

- Add local maintained-source editing for Nuts & Milk Japan, Kit-synthesized
  music preview and MAME stage Playtest. Public source download and permanent
  GUI baseline qualification remain pending.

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
