# Retrolarium: agent guide and project map

Start here for work across Studio, Kit, Core, Disassembler and the game source
repositories. This is a navigation map; read the current task and applicable
checkout instructions before changing anything. Use the row for your task
instead of reading every game's research history.

## First steps

1. Locate the current working checkout and read its AGENTS.md or other project
   instructions when present. Historical absolute paths may be stale; keep
   personal machine paths out of portable project files.
2. Check branch/base commit, dirty files and dependency pins. Preserve parallel
   work and use an explicit working directory for each repository command.
3. Identify the layer that owns the change below. A game source tree, Kit
   catalog pin and Studio build can describe different commits; check the actual
   versions instead of assuming every local HEAD is the tested release.
4. Open the task guide, carry out the authorized scope and report actual checks
   and limits. Adding documentation does not itself authorize a release,
   delegation or new feature implementation.

## Component versions

Bump a component's version only when preparing its release. Studio, Kit, Core
and Disassembler each follow their own release sequence. During development,
record changes under `Unreleased` in the affected component's changelog. Adding
a game, fixing a bug or updating a dependency pin does not by itself require a
version bump.

When preparing a release, update the component's version metadata and changelog
together. Verify the exact dependency commits and leave unrelated component
versions unchanged.

## Repository map

| Repository                              | Responsibility                                                                                                  | Start reading                                                                                                                            |
| --------------------------------------- | --------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Retrolarium Studio, this checkout       | Qt shell, SDK, universal editors, game plugins, GUI driver and application packaging                            | [Architecture](docs/architecture.md), [development](docs/developing.md)                                                                  |
| Retrolarium Kit                         | Non-GUI project preparation, game codecs/limits, source catalog, resource builds, assembler and launch services | [Kit README](https://github.com/Retrolarium/retrolarium-kit), `src/retrolarium_kit/games/`, `studio/`, `core/profiles/repositories.json` |
| Retrolarium Core                        | Shared containers, compression, manifest contracts, native/Python bridge and repository tooling                 | [Core README](https://github.com/Retrolarium/retrolarium-core)                                                                           |
| Retrolarium Disassembler                | ROM/container/mapper/CPU analysis and conservative source emission                                              | [Disassembler README](https://github.com/Retrolarium/retrolarium-disassembler)                                                           |
| RetrolariumLab game source repositories | Maintained assembly, revisions, extracted-asset manifest, native resource facts and root game descriptor        | [Source repositories](https://github.com/RetrolariumLab); the chosen game's README and `.rlj`                                            |
| Longreach Qt                            | Qt SDKs/toolchains used to build and qualify native applications                                                | [Longreach Qt](https://github.com/OpenKaryon/longreach-qt); Studio's [build instructions](docs/developing.md)                            |

For source-backed or ROM-backed document ownership and identifier details, read
[the integration guide](docs/adding_game.md). Core stays game-independent and
Qt-free; Kit owns game codecs; Studio game plugins adapt them to the SDK.
Universal editors and the shell do not gain game-specific format branches.

The current integrated game/revision list is [game status](docs/game_status.md)
plus the selected Kit's `src/retrolarium_kit/core/profiles/repositories.json`.
Do not treat every repository in RetrolariumLab as an integrated Studio game.
The catalog's commit/content hash is the source identity used by Open ROM.

## Choose your task

| Task                                          | Read first                                                                                                                               | Expected result                                                                                                        |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Add a game, from disassembly to review        | [Adding a game](docs/adding_game.md), [source standard](docs/source_project_standard.md), [assignment template](docs/agent_game_task.md) | Exact source build, reviewed resource contracts, Kit/Studio integration, applicable GUI acceptance and related PRs     |
| Annotate a bounded source module              | [Assignment template](docs/agent_game_task.md), the source checkout's README/instructions                                                | Reviewable assembly changes and exact rebuild evidence; essential resource facts, without a historical report pipeline |
| Try the guide with a smaller model            | [NES pilot](docs/nes_agent_pilot.md)                                                                                                     | One revision: split assets, exact assembly, one Studio edit/build path, Undo/Redo and reopen                           |
| Change a codec, native limit or project build | Kit README and its relevant game module; Core README only for shared operations                                                          | Correct extraction/serialization, ownership/capacity checks and focused regression evidence                            |
| Change a Studio editor or plugin              | [Architecture](docs/architecture.md), `src/sdk/`, `plugins/games/<game>/`                                                                | Normal SDK/session/Host integration, Undo/Redo, persistence and honest capabilities                                    |
| Add or run real-ROM GUI cases                 | [GUI regression](docs/gui_regression.md), [workflow matrix](docs/gui_workflows.md)                                                       | Visible-widget scenarios with semantic checks and reviewed ROM hashes; private evidence stays local                    |
| Check scaling, fonts or displays              | [Display regression](docs/gui_displays.md)                                                                                               | Layout/scaling evidence for the declared platform/display matrix                                                       |
| Build, package or prepare a release           | [Development and packaging](docs/developing.md), [changelog](CHANGELOG.md)                                                               | Matching dependency/source pins, native provenance and acceptance of the actual package                                |
| Understand user-facing behavior               | [User guide](docs/user_guide.md), [game status](docs/game_status.md)                                                                     | Accurate behavior and supported limits, not assumptions from internal APIs                                             |

## Working rules that affect acceptance

- New game source releases use `source-1.0` after qualification. Maintain source
  directly with repeatable asset extraction and exact builds. Historical
  reconstruction milestones, Tkinter editors and large audit/report collections
  are not new-project prerequisites. Existing-tag migration is a separate task.
  Ordinary builds must preserve intentional source and extracted-asset edits;
  exact verification and Studio artifact currentness are separate checks. Use
  the integration guide's fresh-workspace build acceptance before handoff.
- Keep native resource ownership, units, pointer bases and capacities explicit
  in the profile/codec/source. A large separate format document is optional; an
  understood writable contract is required. Preserve shared aliases and
  unselected resources.
- Use one project undo stack and normal save/build/consent flows. A direct model
  mutation does not prove a GUI interaction. Missing inputs, skips and pending
  baselines are not PASS; a changed hash also needs the intended semantic edit.
- Private ROMs, extracted payloads, generated game projects, weights, captures
  and full reports stay out of Git. Real-ROM GUI runs are local.
  Security/ACL/race suites and broad suites containing them run on GitHub only
  under the current project policy; inspect scope before running copied test
  commands.
- Ordinary Python tests use tracked or synthetic inputs. Declare external game,
  package or tool prerequisites in `tests/integrations.json` and run their named
  groups explicitly. Native prepared-game checks require `--game-sources`.
  Preserve these integrations when changing default selection; missing requested
  inputs are failures, not successful acceptance.
- Coordinate final source/catalog/dependency pins across changed repositories.
  Match project author identity and commit style. Every Codex-created commit,
  including amendments, contains exactly once:
  `Co-Authored-By: Codex <noreply@openai.com>`.

## Proposals are separate from implementation instructions

[Constrained room generation](docs/proposals/room_generation.md) is a design
proposal, with a Castle-first audit/design scope. Its presence does not
authorize training, model downloads/publication or generator implementation. Use
the current user-approved task to determine the active stage.
