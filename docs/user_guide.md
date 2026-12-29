# Retrolarium Studio: user guide

Retrolarium Studio edits a game's content (levels, graphics, palettes, text,
music and sound effects, demos) and plays the result in MAME. Open your ROM and
the studio finds its game; every game's disassembly also has a `.rlj` file at
the top of its folder that opens it, asking which version of the game to edit.

## Installing

Choose a package for your operating system and processor. The
[0.3.0 targets](../README.md#download) are still in preparation. For older
downloads follow the requirements on the
[release page](https://github.com/Retrolarium/retrolarium-studio/releases).
Check the file against the SHA-256 published for that exact package.

- **Windows** — choose `win-i386` for 32-bit Windows starting with XP SP3, and
  `win-amd64` for 64-bit Windows 7 SP1 and later. Run the matching `-setup.exe`
  to install for your user, or unpack the ZIP into a writable directory. Run
  Setup again to update or repair the installation. Windows may block unsigned
  builds.
- **Linux** — install the `linux-amd64.deb` package with your system package
  manager so it can resolve dependencies. Launch Retrolarium Studio from the
  applications menu or run `retrolarium-studio`.
- **macOS** — open the `macos-amd64.pkg` installer on an Intel Mac and follow
  the prompts. Launch Studio from Applications.

Kit, Python, the assemblers, MAME and OpenDiskSysROM come with Studio. You
supply your own ROMs. Automatic setup downloads the matching game source the
first time you open a game.

## Where your files are

On Linux and macOS the studio keeps MAME settings, saves and your Disk System
BIOS under the current user's application data folder, in the `mame` subfolder.
The packaged emulator and its resources stay in the installation folder.

Set `RETROLARIUM_MAME_HOME` to a writable directory to use the same MAME
settings, saves and Disk System BIOS in Studio and Kit on any platform. Set it
before starting Studio. Existing files stay in their original location.

On Windows the default locations are as follows.

| What                                                        | Where                                                                        |
| ----------------------------------------------------------- | ---------------------------------------------------------------------------- |
| The studio, the kit, Python and MAME                        | `%LOCALAPPDATA%\Programs\Retrolarium Studio` (or where you unpacked the zip) |
| Downloaded games, your ROM copies and your edits            | `Documents\Retrolarium\<repository>`; see the per-game folders below         |
| The kit's assemblers, unpacked on first use                 | `%LOCALAPPDATA%\Retrolarium\toolchains`                                      |
| The kit's own settings (such as MAME)                       | `%LOCALAPPDATA%\Retrolarium\settings.json`                                   |
| Verified repository records                                 | `%LOCALAPPDATA%\Retrolarium\Kit\verified`                                    |
| Additional saves and recorded movies                        | `%LOCALAPPDATA%\Retrolarium\Retrolarium Studio`                              |
| MAME's settings and saves                                   | `mame\cfg` and `mame\nvram` in the studio's folder                           |
| Your Disk System BIOS, if you chose one                     | `mame\roms\fds` in the studio's folder                                       |
| The studio's own settings (language, MAME, recent projects) | the registry, `HKEY_CURRENT_USER\Software\Retrolarium`                       |

Updates keep all of these. If Windows Setup cannot read the installation's
`installed-files.txt`, run Setup again to repair the installation before
uninstalling. The uninstaller keeps MAME settings, saves and your FDS BIOS
unless you select the option to delete your data.

Uninstalling removes the studio and the unpacked assemblers. It also removes
your games, settings, additional saves/movies and verification records, but only
if you tick that option. Custom projects and ROMs outside these application data
folders are not selected for removal.

Famicom Disk System games (Super Mario Bros. 2, the Disk System Super Mario
Bros.) play on OpenDiskSysROM. If one misbehaves on it, choose your dump of the
console's BIOS (`disksys.rom`) in File → Settings, and disk games play on that
instead.

Vs. Super Mario Bros. plays on MAME's Vs. System arcade board. The kit writes
each build as the board's ROM chips, so an edited game runs without MAME's
warning about unknown chips, and sets the cabinet to free play: Enter starts a
game, right Shift drops a coin.

Building the studio yourself, or running it from a source checkout, is described
in `developing.md`.

## Interface language

Studio and Windows Setup support 20 interface languages and regional variants.
They include English, Arabic, Brazilian Portuguese, Czech, French, German,
Indonesian, Italian, Japanese, Korean, Polish, Russian, Spanish (Spain and Latin
America), Thai, Turkish, Ukrainian, Vietnamese, and Chinese (simplified and
traditional).

Studio uses the system language until you choose one in File → Settings. Restart
Studio to apply the change. Arabic mirrors the shell while game maps, timelines
and playtest screens keep their original orientation. Some standard dialogs
depend on the translations included with Qt or the operating system. Names from
the games themselves (areas, enemies, versions) stay as the disassembly writes
them.

Studio and Windows Setup use system fonts for Arabic, Chinese, Japanese, Korean
and Thai. If the required characters are missing, the language list shows the
English name. Selecting it keeps your current language and suggests a font.
Install the language pack or font and restart. For Chinese, Japanese and Korean
on Debian, the package is `fonts-noto-cjk`.

If the system or saved language lacks a suitable font at startup, Studio uses
English for that session and keeps your saved preference.

## Opening a game

The simplest way is File → Open ROM… (Ctrl+Shift+O, or the first button on the
start screen): choose your ROM and the studio finds its game and version. The
first time, it downloads the game's disassembly at the tag or commit pinned by
the kit from the RetrolariumLab organisation on GitHub (no Git needed) into
`Documents\Retrolarium\<repository>`; later it reuses that folder, or any
disassembly whose `.rlj` you opened before. A ROM the studio does not know (a
hack, a translation, a bad dump) or a game it cannot edit yet is named as such.

Before it first runs a downloaded disassembly's own Python scripts (to split its
assets from your ROM and to build the game), the studio asks you, with a link to
the exact commit on GitHub. Consent is tied to the pinned catalog digest;
changed scripts are refused. Verification records are kept outside projects.
Moving an old project or opening a project from an older Kit requires a new
comparison with the pinned archive; a marker shipped inside a project grants no
trust. If you refuse, nothing from the disassembly runs.

Recognition uses the SHA-256 of the complete file. See the
[supported revisions and hashes](https://github.com/Retrolarium/retrolarium-kit/blob/main/docs/supported_roms.md).
Different iNES/fwNES headers or interleaved `.smd` dumps may not match, even
when their game payload is equivalent. They are not normalized silently. An
unidentified ROM can open as a generic ROM project. If Kit is missing or
identification fails, the studio reports the error in Messages and asks whether
to open the ROM without source files. Choosing Open the ROM opens a regular ROM
project; Cancel leaves the current project unchanged.

Editable documents stay within the project's tree. A Kit-generated ROM project
under `<game>/.retrolarium/<revision>` may also edit files in that game's tree,
including `hack/<revision>`. Absolute paths and links leading outside that
boundary are refused, and the actual write paths are checked again on save.
Hand-written projects should keep their documents under their own folder;
repository-backed ROM projects use the layout generated by Kit.

A disassembly already on disk opens the same way through its `.rlj`. Open the
game's `.rlj` (for example `super_mario_bros.rlj` at the top of the disassembly)
with File → Open project (Ctrl+O). The studio lists the versions the disassembly
knows (Super Mario Bros.: Japan/USA, Europe, PlayChoice-10, Vs., Disk System,
All Night Nippon, Super Mario Bros. 2) and says which already have their ROM.
Pick one:

- If its ROM is not there yet, the studio asks for it, checks that it is that
  exact version and copies it into the folder. Your file stays unchanged.
- Studio prepares a workspace for the selected revision. A build writes a
  separate ROM. The table below shows where to find the working documents.
- Recent projects remembers the version: reopening it skips the question. File →
  Open another version… asks again.

Each version keeps its own edits. Back up the downloaded game folder, including
its ROMs and the hidden `.retrolarium` directory. Git does not track these
private workspaces.

| Games                           | Editable documents, relative to the downloaded game folder                |
| ------------------------------- | ------------------------------------------------------------------------- |
| ROM-backed NES and FDS projects | `hack/<version>/`                                                         |
| Nuts & Milk                     | `.retrolarium/jp/nuts-milk-source/content/`                               |
| Flicky                          | `.retrolarium/ue/flicky-source/content/workspace/`                        |
| Alien Soldier                   | `.retrolarium/<version>/alien-soldier-source/content/`, with `jp` or `eu` |

`.retrolarium/<version>/original/` keeps the unedited documents used to restore
and upgrade a project. Source snapshots also include the assembly and the
snapshot record the build needs. Preserve the whole workspace when moving it.

To share the result, use File → Create IPS patch…. The patch applies to the
matching original ROM with an IPS patcher.

A project can also be passed on the command line, optionally with a document:
`retrolarium-studio.exe game.rlj --document levels/round-01`.

A newer studio sometimes edits data an older project lacks (a demo, sound effect
tables, map objects). Opening that view saves your edits, runs the kit's upgrade
for the game and opens the view when it is done; the editor area says
*Preparing…* meanwhile.

## The views

Every game lists the same views, in this order, where the game has them:

| View       | What it edits                                                  |
| ---------- | -------------------------------------------------------------- |
| Levels     | maps, rounds, rooms: paint blocks, move objects and enemies    |
| Tiles      | pattern tables, pen by pen                                     |
| Metatiles  | blocks built from patterns                                     |
| Palettes   | colour tables, previewed where the game uses them              |
| Animations | sprite frames and their sequences                              |
| Screens    | title, logos, guide, ending and credits screens                |
| Text       | the game's strings in its own font                             |
| Sound      | music on a piano roll, then sound effects; Listen plays either |
| Demo       | the attract / title demo: Loop plays it, Record replaces it    |
| Playtest   | the edited build in MAME, from the start or from the selection |

Every edit is one undo step; Save writes the changed documents; Revert returns a
document to how it came from the source.

## Room objects

The map editor keeps the selected Cells or Objects layer when you open another
room of the same game.

In Castle Excellent, select an object and press Ctrl+C to copy it, then Ctrl+V
to paste it in this room or another room. The copy appears in the nearest empty
space to the mouse pointer. When the pointer is outside the room canvas, the
search starts at the copied object's original coordinates. The whole object must
fit without overlapping walls or another object. Each paste is one undo step and
respects the game's object and storage limits. Delete removes the selected
object.

Castle Excellent elevators, moving platforms and pulley-controlled lift parts
are drawn at their room-entry positions in both the room editor and the castle
overview. They come from the Cells layer, so move their marker cells there; they
are not extra static object records. The object-slot counter includes them, and
Build refuses rooms whose static and cell-created objects together exceed the
runtime limit.

The Castle Excellent overview opens fitted to the viewport and keeps every room
at native resolution. Turn the mouse wheel to zoom into the point under the
pointer; drag with the middle mouse button to pan. The Zoom control changes the
same scale. Pixels stay sharp at whole-number zooms, and selecting or
double-clicking a room still selects or opens that room at any scale.

## Games

| Game              | Notes                                                                                                                                                                                                                                                                                                                                                                                  |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Super Mario Bros. | areas with objects and enemies, world routes and physics (World), music, 18 sound effects (the 1-up, power-up, vine and brick tables are editable: drag their notes), title demo, playtest from any column (Japan/USA, Europe, PlayChoice-10); the Disk System versions play from power-on, and Vs. Super Mario Bros. plays from power-on on MAME's Vs. System board, set to free play |
| Castle Excellent  | rooms with objects, room cells, music track sets and sequences, 5 sound effects with their parameter table, title demo, playtest from any room                                                                                                                                                                                                                                         |
| Solomon's Key     | levels with mirrors, music and effects, demo, playtest from any level; USA, Europe and the Japanese Solomon no Kagi                                                                                                                                                                                                                                                                    |
| Pac-Man           | Japan v1.0 and v1.1, maze, round rules, actors, screens, sound, attract demo and Playtest by round. Older expanded projects require a compatible profile.                                                                                                                                                                                                                              |
| Nuts & Milk       | Japan, 50 stages, collectible slots, timers, bonus settings, tiles, metatiles, palettes, title screen, motion, music and effects. Playtest starts at a selected stage.                                                                                                                                                                                                                 |
| Flicky            | rounds and bonus rounds (seesaws, tigers, chick spawn), FM voices and envelopes, screens with movable title sprites, attract demos, playtest by round                                                                                                                                                                                                                                  |
| Doraemon          | World 1 city and underground (blocks and objects, hidden ones translucent), World 2 routes (enemy spawns, secret item screens), World 3 underwater rooms (persistent objects and each room's spawn schedule), help and title screens, music for four drivers and 93 sound effects, World 1 demo, playtest from a block, stage or room                                                  |
| Alien Soldier     | Japan/Europe; stage maps and objects, sprite mappings and boss previews, tiles and palettes, screens, text, sound and four attract demos; Studio 0.2.0 or current source                                                                                                                                                                                                               |

**Nuts & Milk** shares a terrain data budget across stages. To add a collectible
when all slots are in use, remove one first. Music preview includes unsaved
pitch edits. Note timing and the order of motion frames are fixed. Audition the
three action-triggered noise effects separately. Playtest uses a temporary
launch image. See [game status](game_status.md#nuts--milk-japan) for details.

Alien Soldier (Studio 0.2.0 or a current source build) supports Japan and
Europe. Levels groups stages by their shared block sets and shows their camera
bounds, spawn lists and 32×32 blocks. Play from selected reaches a stage through
the password screen. Objects and Animations use source art and recorded palette
contexts. Unverified objects appear as outlines. Sound exposes songs, effects,
FM instruments, PSG envelopes and DAC samples. Demo edits the four attract
inputs. Each encoded payload must fit its existing allocation.

The game's
[editing guide](https://github.com/RetrolariumLab/alien_soldier_src/blob/main/docs/retrolarium.md)
describes the constraints. Runtime acceptance currently covers the Japanese
attract sequence on a relocated build. Full-game replay and European runtime
coverage remain outside that acceptance baseline.

## Sound effects

NES sound effects are code, not note streams. The kit runs the game's own effect
routines frame by frame and records the sound chip, so the piano roll shows
exactly what each channel plays (one tick is one frame) and Listen renders it.
Notes that come from a data table can be dragged to another pitch the table can
hold; the rest are shown read-only.

## Finding the built ROM

After a successful build, **Open build folder** appears beside **Build** and in
the **Run** menu. It opens the folder containing the last built ROM.

## Playtest

Play builds the project and starts it from power-on. *Play from selected* starts
where the open document points (a round, an area column, a room, a block); the
boot and title are skipped and hidden. The game runs in the Playtest view; Pause
and Stop are in the toolbar.

## When something goes wrong

- **"Retrolarium Kit was not found"** or **"The Python that runs the kit was not
  found"**: part of the installation is missing; run the setup again (it repairs
  the studio).
- **"MAME was not found"**: choose `consoles.exe` in File → Settings, or run the
  setup again.
- **Windows stops the setup or the studio**: see Installing above (SmartScreen,
  Smart App Control).
- **"This file is … not …"** when choosing a ROM: it is another version (or a
  changed copy); the message names the version it is.
- **"MAME needs the Famicom Disk System BIOS … OpenDiskSysROM is missing"**: the
  kit lost its copy of the free BIOS; reinstall the studio, or choose your
  `disksys.rom` in File → Settings.
- **"<view> cannot be opened"**: the project has no data for that document and
  the kit could not add it; Messages and Build output show the kit's error.
- **A build fails**: Build output has the kit's log and Messages its error.
