# Retrolarium Studio: architecture

How the studio is put together, for people changing its code. Building it is
described in `developing.md`.

The look follows the Industry design system: steel-blue accent, Barlow / Barlow
Condensed / IBM Plex Mono, square corners, hairlines and corner registration
marks, in dark and light themes.

## Principle

The studio knows nothing about games. The shell and the universal editors
(TileMap, Tile, Palette, Composition, Table, Sequencer, Emulator) are configured
by a game profile. Everything platform- or game-specific (formats, codecs,
renderers, build and playtest steps) lives in `plugins/`.

## Layout

```text
src/
  frame/     studio window and dialogs: own title bar on the native Windows frame
  theme/     design tokens, fonts, style sheet, QProxyStyle, icons, painting helpers
  widgets/   reusable themed widgets (buttons, segments, chips, fields, lists, tabs)
  sdk/       plugin contracts: project file, plugin, session, editor models
  runtime/   host services: one kit/tool process at a time, kit and MAME lookup,
             MAME embedded into a widget, WAV playback
  editors/   universal editors working only through sdk models (TileMap, Tile,
             Palette, Table, Composition, Sequencer, Emulator)
  shell/     main window: toolbar, kind rail, document list, editor host,
             inspector, bottom panel, status bar
  gallery/   theme gallery: every component on one page, the visual test bench
  app/       entry point; the only code that names concrete plugins
plugins/
  platforms/   what a console's games share
    megadrive/ VDP patterns, CRAM colors, tile words, Enigma (over
               ../retrolarium-core); Qt-free
    nes/       master palette, palette packet layout; the resource bundle and
               the CHR and palette-table editors NES games share
  games/       one plugin per game
    smb/       Super Mario Bros.: data/ resource bundle and area catalog,
               render/ level renderer and painter, plugin/ session and models,
               tests/ golden tests over the game repository's corpora
    pacman/    Pac-Man: maze, screens, sound
    castle_excellent/    Castle Excellent / Castlequest: rooms, painter, tables
    solomon/   Solomon's Key: rooms, painter
    doraemon/  Doraemon: city, underground, World 2 and 3 maps, objects
    nuts_milk/ Nuts & Milk (Japan): levels, screens, metatiles, palettes,
               motion, music and stage Playtest
    flicky/    Flicky (UE): data/ documents and codecs, render/ scene
               renderer, plugin/ session and editor models, tools/ level writer
    alien_soldier/    Alien Soldier (JP/EU): source-backed documents, stage maps,
               objects and boss compositions, sprite art, sound and demos
  builtin_plugins.cpp   registers the linked plugins
resources/   bundled fonts (OFL), the brand set and the Qt resource file
tools/       Docker build and run scripts
```

The CMake targets enforce the layering: plugins link `studio_sdk` only, the
shell never links a plugin, and only the app links both.

| Library                             | May use                                 |
| ----------------------------------- | --------------------------------------- |
| `studio_ui` (theme, widgets, frame) | Qt                                      |
| `studio_sdk`                        | Qt Core/Gui (+ QUndoStack from Widgets) |
| `studio_runtime`                    | sdk, Qt Core/Gui/Widgets, Win32         |
| `studio_editors`                    | ui, sdk, runtime                        |
| `studio_shell`                      | ui, sdk, editors, gallery               |
| `platform_megadrive`                | nothing                                 |
| `flicky_data`                       | megadrive, Qt Core/Gui                  |
| `flicky_plugin`                     | flicky_data, sdk                        |

Alien Soldier adds `alien_soldier_data` (Mega Drive formats and Qt Core/Gui) and
`alien_soldier_plugin` (data and SDK). The kit owns its source snapshot,
revision ROM hashes and document codecs. The plugin presents the documents and
describes build, preview and playtest processes through the same host API.
`alien_soldier_session_test` loads the game repository's prepared JP project;
the game's reader catalogs and independent references stay in that repository.

## How a plugin plugs in

1. The shell reads the `.rlj` with `sdk::ProjectFile` and asks
   `sdk::PluginRegistry` for a plugin whose `canOpen()` accepts it.
2. `Plugin::open()` returns an `sdk::Session`: profile, rail kinds, document
   lists, and one project-wide `QUndoStack`.
3. For a picked document the session returns an `sdk::EditorModel` subclass
   (`TileMapModel`, …). The matching universal editor draws it; the inspector is
   generated from `EditorModel::inspect()`.
4. Every edit is a command on the session's undo stack; saving and dirty marks
   are the session's job.
5. Build, Play and previews go through `sdk::Host` (`runProcess`,
   `launchEmulator`, `playAudio`, `locateKit`, …). A plugin describes a process
   as an `sdk::ProcessSpec`; the shell runs it, streams stderr to Build output
   and hands stdout back (the kit answers in JSON).

## Kit processes

`runtime::ProcessRunner` runs one kit (or tool) process at a time. On Windows
the program starts inside a job object (`runtime::ProcessTree`), together with
everything it starts: the assemblers, a game repository's scripts, an emulator
the kit drives. Cancelling, a timeout, closing the project and the program's own
exit end the whole tree, and the job also ends it when the studio itself goes
down. MAME, which the studio embeds, runs in a tree of its own. Builds for
development on other systems end only the program itself.

### Consent to a repository's scripts

Open ROM downloads a game's repository, whose own Python scripts (asset split,
checks, builds) the kit runs. It runs them only with the user's consent, given
once per repository and content hash. Without it, the kit command exits with
code 3 and prints one JSON object on stdout:

```json
{"schema": "retrolarium.consent-needed", "schema_version": 1,
 "repository": "<name>", "commit": "<40 hex digits>",
 "content_sha256": "<hex>",
 "url": "https://github.com/<org>/<repository>/tree/<commit>"}
```

`MainWindow::runProcess` recognises it for every kit command
(`runtime::RepositoryConsent`), asks the user with a link to the commit, keeps
the answer in the studio's settings (`consent/<repository>/<content_sha256>`)
and runs the same command again; a refusal reaches the caller as a cancel.
`ToolLocator::kitCommand` passes every hash consented to, comma-separated, in
`RETROLARIUM_ALLOW_REPOSITORY_SCRIPTS` on each kit run.

### Timeouts

The kit limits each of its steps itself: a repository's split, check or build
script (`SCRIPT_TIMEOUT`) and an assembler build (`BUILD_TIMEOUT`) get at most
15 minutes. The studio's `ProcessRunner::kTimeoutMs` is a backstop 5 minutes
longer, 20 minutes, so the kit reports its own timeout first. Change both sides
together.

## Libraries and pattern sheets

A model offers things to place or paint with as an `sdk::Library`. Where it
shows is the model's choice, and switching is one line: return it from
`EditorModel::sheet()` to put it in the work area beside the canvas (sized to
pick from), or set it as `Inspection::library` to put it in the inspector's
right column. `Library::grid` draws either as a tile sheet sixteen to a row
instead of labelled entries. Both places pick on click and drag onto the canvas;
a map model can also let the right button pick
(`TileMapModel::rightClickPicks`). SMB puts its pattern tables beside the canvas
(Metatiles, Screens, Animations) and its level objects in the inspector.

## Theme rules

- Colors come only from `theme::Tokens` (`src/theme/tokens.*`). Widgets read
  `theme::current()` in `paintEvent` and repaint on `Theme::changed`.
- Canvas overlays that sit on game pixels (selection, object tags, the
  checkerboard) use `theme::canvas::*` and stay the same in both themes.
- The style sheet (`src/theme/stylesheet.cpp`) is generated from the tokens.
  Widgets opt into roles with dynamic properties (`surface`, `divider`, `tone`,
  `variant`, `badge`, `field`) instead of object names.
- Qt style sheets cannot express letter spacing or uppercase, so fonts are never
  set in the sheet. Use `theme::font(TextRole, cssPixels)` or `ui::Label` roles.
- Icons are Lucide-style paths rendered by `theme::icon(name, tone)`; their
  color follows the theme and the button state. Plugins can add glyphs with
  `theme::registerIcon`.
- Dialogs derive from `frame::StudioDialog` (messages: `frame::MessageDialog`),
  never `QMessageBox`, so they carry the same title bar.
- Top-level windows derive from `frame::StudioWindow`. Its title bar holds the
  app mark, the menus, a centred title and the window buttons. On Windows the
  native frame stays (Aero Snap, shadow, resize borders, maximize animation,
  Windows 11 snap layouts on the maximize button): only the caption is removed
  in `WM_NCCALCSIZE` and `WM_NCHITTEST` maps the bar back to caption, resize and
  maximize hits. Use `menus()` rather than `QMainWindow::menuBar()`.

## Brand

`resources/brand` is the Retrolarium brand set ("Scanline R", see its README):
SVG and pixel-snapped PNG icons, the Windows `.ico`, the macOS `.icns` and the
Linux hicolor tree for packaging. The studio uses the `.ico` for the executable,
the accent tile as the window and taskbar icon in the light theme and the dark
tile in the dark one, and the mark (`mark.svg` on light, `mark-on-dark.svg` on
dark) in the title bar, the welcome page and About; `theme/brand.hpp` hands them
out for the current theme.

## Fonts

`resources/fonts` bundles Barlow, Barlow Condensed, IBM Plex Sans, IBM Plex Sans
Condensed and IBM Plex Mono from [google/fonts](https://github.com/google/fonts)
under the SIL Open Font License 1.1 (`resources/licenses/OFL-*.txt`).
