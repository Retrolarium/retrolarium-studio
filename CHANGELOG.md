# Changelog

What each Retrolarium Studio release brings. `tools/release.py notes` takes the
section of the version it packages for the release description; add it before
packaging a release.

## 0.3.0 — Unreleased

- Use the Kit revision with complete license metadata in its CRT test fixtures.

- Use an isolated snapshot of current ROM edits for both Playtest and Movie,
  keeping it alive through playback without saving the project.

- Open a selected ROM in a new project when a remembered project has missing
  working bytes or a damaged original, preserving the old files.

- Check packaged Kit license hashes alongside payload and corresponding-source
  records.

- Read display reports as UTF-8 and populate fresh assembler checkouts even when
  their HEAD already matches the pin.

- Use the Kit revision whose installed Core dependency matches the CI pin.

- Verify the CRT source against the pinned Qt recipe and link the exact source
  record in the release index.

- Report damaged ROM associations after recovery and keep unfinished inspector
  edits when entering Playtest or selecting another map cell.

- Build both Windows release targets with pinned C++23 Longreach CRT SDKs,
  preserving separate local and reviewed package modes.

- Match Windows notices and setup contents to the selected runtime and use
  release target names for both ZIPs and installers.

- Apply the next movie frame reset or power command when loading a matching
  state in Play or Resume.

- Keep unfinished inspector input available for correction when changing
  sections or documents.

- Keep the original ROM separate when reopening restored projects. Ignore stale
  associations without a usable working image.

- Finish pending Piano Roll gestures before building or playing. Reject SMB
  object positions that would end the level data.

- Reuse the selected ROM to restore a missing source image. Check a remembered
  working copy before reopening it for an edited ROM.

- Give each movie its own playback files and allow Resume after Stop movie
  without restarting the game.

- Show the correct PRG address for old iNES headers and leave bytes after CHR
  ROM unlabelled in Hex.

- Check delay-loaded Windows imports by name and ordinal alongside regular
  imports in the Longreach build.

- Add an offline Longreach CRT build for Windows Studio components, Kit
  assemblers, NSIS, MAME, YY-Thunks, CPython and its 20 extension modules
  alongside the existing package build. Check the assembled interpreter against
  the DLLs it ships. Validate the rebuilt Kit toolchains without a private VC100
  DLL. Compare each file in the local installer and portable ZIP with the staged
  package.

- Refresh reviewed workflow source evidence and separate Lua, packaged-tool and
  prepared-game checks from self-contained tests. Register native game
  integrations only with an explicit project root.

- Leave unmatched SMB routes unselected and derive shared terminator space from
  the next stream independently of the most recent Save.

- Clear index selections after Undo and Redo, reveal the Hex cursor, report 32
  KB PRG windows correctly, and finish failed document preparations.

- Validate text capacity in decoded tiles and reject terminator tiles in Pac-Man
  fixed screen packets.

- Cancel movie input and its timer on explicit Stop while preserving the timer
  after natural playback completion.

- Verify original ROM copies before Revert and show cartridge addresses and
  Japanese header titles correctly.

- Finish object gestures before deletion or paste, preserve object rows and
  playtest positions, and refuse invalid fixed-width text without clearing it.

- Retain selected Playtest speed and movie stop frames, track the running
  interface language, and reuse registered installer shortcuts.

- Keep only the current frame of controller input during ordinary playtests
  without rewind. Movie recordings retain their full input log.

- Reserve the Pac-Man packet terminator in the inspector, brush and text editor
  while keeping all tiles available for the title logo.

- Keep recording when a project switch or close is cancelled.

- Reserve recording names across Studio sessions. Resume from the prepared
  frames and stop if the recording cannot be read in full.

- Read legacy iNES mapper numbers consistently with Core and honor
  RETROLARIUM_MAME_HOME on Linux and macOS.

- Check the revision before resuming movies, record the MAME machine for PAL
  timing and use the original board for direct ROM playtests. Movie commands
  also work with disassembly presets. Continue recordings without a ROM hash in
  a separate copy and mark estimated durations with a tilde.

- Rebuild Alien Soldier before Play when the source snapshot or the set of
  editable documents changes.

- Respect the declared Mega Drive cartridge range and partial final words when
  displaying or repairing the header checksum.

- Keep route callbacks on the selected document, retain button combinations and
  reserve Pac-Man packet controls. Refresh notes on undo and show PAL music and
  effect durations.

- Preserve unrelated Start menu shortcuts and report only failed removals during
  uninstall.

- Finish pixel strokes and sprite drags before switching views or undoing.
  Separate hex fills from typing and update live boss poses during drags.

- Keep failed movie saves available for retry before closing or loading a state.
  Preserve held keys during updates, refuse an unavailable project lock and
  leave unreadable emulator settings intact.

- Match Playtest controls to the selected start, keep pad keys working across
  keyboard layouts and show PAL movie times. Check movie startup and final
  saves, and keep a recording open when Stop cannot save it.

- Cancel pending previews on Stop, respect muted channels and clock Mega Drive
  noise once per full PSG period.

- Keep route starts and demo selections aligned through Undo, restore drag
  origins and allow over-budget mirror sets to shrink.

- Refresh generic tile ranges after NES header edits, recognize FDS projects and
  verify Flicky build inputs and output by content.

- Use the full installed file list to preserve nested user files when
  uninstalling on Windows.

- Finish map edits before saving or changing documents, reset Hex selections on
  jumps and respect cancellation in Recent.

- Keep placement offsets during drags and edit the visible Alien Soldier map.
  Count encoded glyphs and keep repeated notes selected as their duration
  changes.

- Use original Flicky placements and Castle ending lines after reopening, and
  select rounds, palettes and mirror schedules by choice index in every
  language.

- Confirm state operations after the emulator responds, compare movie commands
  when loading and handle audio preview failures on Linux and macOS.

- Carry document selection through project preparation, refresh document details
  after edits and share playtest input handling across toolbars.

- Preserve unlisted files when upgrading Windows installations. Keep the last
  recording recoverable on replacement failure and protect pending demo imports.
  Keep tile edits inside their bank and preserve the map in Mode 7.

- Keep rejected edits in place when using the toolbar and show the valid range
  for incomplete numbers. Mark edited SMB tile and palette documents.

- Disable conflicting playback commands during demo recording. Release the
  original Playtest key even when Shift changes its symbol.

- Windows Setup lists files it could not transfer and shows the backup folder
  for recovery after an update.

### Editing and Playtest

- Commit the active field before saving, building or closing. Finish demo
  recordings before switching projects and pause animations when dragging a
  part. Keep newly added resources across Undo after a project upgrade.

- Open Nuts & Milk Japan from your ROM. Edit 50 stages, objects, graphics,
  metatiles, palettes, the title screen, motion, timers, music and sound
  effects. Preview pitch edits before saving and try the selected stage in MAME.

- Open the output folder from the toolbar or Run menu after a successful build.
  Reopen Alien Soldier projects faster by reusing unchanged source exports.

- Play inside Studio on macOS with keyboard input, Pause, Resume and Stop. Keep
  the emulator view alive until shutdown completes.

- Choose from 20 interface languages and regional variants in Studio and Windows
  Setup. Both check font coverage before switching. Studio can fall back to
  English for a session while preserving the saved preference.

- Use scrollable navigation and inspector panels in windows down to 960×540.
  Increase text size on macOS.

### Projects and builds

- Offer to open an unrecognized ROM as a generic project and keep the
  identification details in Messages.
- Check document paths before writing while allowing Kit projects to edit their
  game's sibling `hack/` folder. Restore metatile saved-state markers and report
  invalid artifact paths.
- Handle Unicode paths to Windows projects, assembler includes and ASL message
  files. Keep packaged Kit imports available to isolated Python without writing
  bytecode into the installation.
- Cover 19 ROM revisions with 175 editor scenarios and 210 workflow scenarios.
  Use the macOS system pointer for Castle object paste tests. Keep private ROMs,
  extracted values and run reports outside the public test recipes.

### Packaging

- Prepare Windows x86 and x64 together, Linux x64 DEB and macOS Intel PKG with
  Longreach Qt and LLVM. Ship a private Python runtime and the matching Kit
  tools per target. Avoid compressing the Windows installation payload twice.
- Check runtime requirements across Linux binaries and all macOS slices. Record
  SDK revisions and the macOS build host. Verify both Windows installers against
  their ZIP payloads.
- Include font, D-Bus, Wayland, X11 and OpenSSL notices, pinned source links and
  instructions for relinking static Qt. Public packaging requires coordinated
  source revisions and a completed review for each target.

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
