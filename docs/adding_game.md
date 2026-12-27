# Adding a game: agent workflow

For the wider repository/task map, start with the [agent guide](../AGENTS.md).

Take a game from reproducible source to editable Kit/Studio documents, local GUI
acceptance and coordinated PRs. New source repositories follow the
[maintained-source standard](source_project_standard.md) directly. Do not
reproduce the historical reconstruction reports, releases, audit toolchains or
standalone editors. Use the [assignment template](agent_game_task.md) for a full
task or a bounded annotation handoff. The [NES agent pilot](nes_agent_pilot.md)
tests this guide with one small game and one asset-edit/build path before
expanding integration coverage.

The user's current task defines the authorized stages, revisions and publication
scope. Continue already authorized work and ask only for missing decisions or
inputs. This guide does not authorize a new game, delegation, commit, merge, tag
or release on its own.

## 0. Establish scope and ownership

Read applicable checkout instructions. Record branch/base commit and dirty
files; preserve other work. Use current workspace locations and explicit working
directories. Locate existing source, Kit adapters and Studio plugins before
creating replacements. A new ROM revision may need an extension rather than a
new game plugin.

Record game/platform, exact intended revisions/hashes, source origin, assembler
and supported editor capabilities. Distinguish the source milestone, application
version and profile/schema versions. Default first source release for a new
qualified project: `source-1.0`; do not manufacture earlier tags.

| Repository   | Owns                                                                                                                                           |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| Game source  | Annotated assembly, revision entry points, extraction manifest, root game `.rlj`, native game profile where used, essential source/build facts |
| Disassembler | Container/mapper/CPU analysis and conservative source emission when reconstruction needs it                                                    |
| Core         | Shared manifests/codecs/native bridges; change only for genuinely reusable operations                                                          |
| Kit          | Game resource decode/validate/build, source catalog, initial view templates, CLI/Studio services and native limits                             |
| Studio       | Game plugin, rendering/session/model adapters, editor presentation and built-in registration                                                   |

Follow [architecture](architecture.md). Universal editors/shell do not contain
game format branches. Kit imports downwards: core -> platform -> games -> studio
-> cli; games do not import other games.

## 1. Obtain source and establish exact rebuilds

| Starting point                   | First action                                                                                                                |
| -------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Suitable existing reconstruction | Verify origin, revisions and build; extend it instead of disassembling again                                                |
| New disassembly                  | Inspect actual CPU/mapper/container support, emit conservative source, establish complete coverage and exact reconstruction |
| Supported game, new revision     | Map revision differences and prove the new build plus affected existing revisions                                           |

For a new disassembly, use the relevant `rldisasm` backend and its current
documented options. Do not force an unsupported mapper into a similar profile.
Preserve unclassified bytes as explicit data; a whole-ROM `incbin` is not a
completed reconstruction. Separate CPU/bus/bank/file coordinates and secondary
CPU programs. The generated manifest can be built and verified using
`rltool project build <manifest.json>` and
`rltool project verify <manifest.json>`.

For existing source, use its revision build. Castle, for example, has
`make verify REVISION=castlequest-usa` after documented asset preparation. Do
not copy its game-specific script layout or all its test targets into a new
project.

Extract private payloads using a declared manifest. Preserve origin/notices.
Ignore ROMs, extracted assets, generated workspaces, build products and reports.
Before annotation, rebuild each claimed revision byte for byte. Record complete
input/output hashes and sizes, source identity, toolchain and command in compact
local evidence. Check the full container, not just its payload. Never modify the
reference ROM to fit a guessed revision.

### Make the maintained build usable before integration

An exact rebuild is necessary but does not establish an editable source project.
Use the compact layout in the [source standard](source_project_standard.md):
maintained assembly in `src/`, linker/native configuration in `config/`, an
asset manifest and ignored extracted payloads under `assets/`, and ignored
outputs in `build/`. A directory called `generated` must not be the only home of
hand-maintained code. Keep one documented source build interface; select a
revision entry even when there is currently only one revision.

Define these commands distinctly:

| Operation                   | Contract                                                                                                                |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Split                       | Validate the reference ROM and extract private assets; clearly warn that repeating it overwrites asset edits            |
| Build                       | Assemble the current source and existing extracted assets, including intentional edits; never silently split/reset them |
| Exact verify                | Build and compare the complete output with the declared original ROM; deliberate changes must fail this check           |
| Studio prepare/build/verify | Prepare a separate project, build its documents and check artifact currentness; a changed current artifact can be valid |

Use the Kit-verified assembler/linker, portable directory operations and a
predictable output path. For ca65, retain `.dbg`, `.lbl`, `.map` and `.lst`
outputs useful for debugging and profile placement checks. Avoid a second
Makefile using unrelated system tools or a giant manual dependency list; a small
always-rebuild recipe can be appropriate for a small game.

Run the following in a fresh tracked-file export or clone with no old build
products, prepared projects or previously extracted payloads:

1. Supply only the hash-matched private ROM; split, build and verify the exact
   full image.
2. Make one understood, fixed-width assembly change. Build must contain that
   change, exact verification must reject it, and reverting must restore the
   original hash.
3. Change one extracted asset without changing its size. Build must consume the
   edit; exact verification must reject it. Restore the asset and verify again.
4. Confirm missing assets, missing/mismatched required ROMs and unsupported
   revisions fail clearly. Revision checks must not silently count absent inputs
   as verified.

Choose these as ordinary functional checks, not a broad suite. Keep mutation
examples and evidence private when they contain game data. A successful build
that ignored the edit is a failure, even if its output matches the original.

**Stage complete:** intended revision builds match exactly, controlled source
and extracted-asset edits survive ordinary builds, and restoration returns the
original hash. Missing inputs and unsupported mappings are explicit. A check of
only present ROMs is not evidence for absent revisions.

## 2. Annotate and hand off maintained source

Use meaningful module/RAM/routine/table names supported by evidence. Record
entry points, register/RAM effects, resource boundaries, pointers and revision
differences where they matter for maintenance/editing. Current shared source
lint limits semantic labels to 40 characters; required external names need
justified exceptions through the existing linter mechanism.

Separate confirmed facts, derived conclusions and hypotheses. Keep unknowns near
the affected code or in one short list. Full engine understanding is not a
prerequisite for a well-defined editable resource; unknown ownership/encoding
inside that resource blocks writing it.

When introducing symbols, preserve bank mapping, endian/relative bases and CPU
address modes. A symbolic operand can change instruction width. Rebuild after
bounded changes and investigate differences; do not patch expected bytes or
goldens. Counts of renamed labels are not a completion measure.

If annotation is delegated, assign non-overlapping modules/ranges and revisions.
The receiving agent reviews the diff and exact-build evidence before integrating
it. Do not launch additional agents unless delegated work is authorized.

Deliver annotated source, exact-rebuild results and the resource facts needed
next. Put explanations in source comments/profile/codec contracts first. Do not
require a RAM encyclopedia, a report per format, a permanent renaming ledger or
replay of old Ghidra passes. Direct assembly is authoritative after handoff.
Relocation/runtime evidence is required for claims being made, not as an
automatic historical milestone for every game.

Name confirmed structure fields and constants where they improve actual reads
and writes, not just in an unused RAM include. Qualify shared scratch by its
routine/phase lifetime. Give important state-machine branches meaningful names;
address-based local labels may remain where they aid navigation. Check register
effects, coordinate units and fixed placement while making bounded changes.

**Stage complete:** reviewed source remains byte-identical and editable resource
contracts are understood or explicitly read-only. Source preparation ends here
for an annotation-only task; it does not create an unrequested plugin/release.

## 3. Add the game to Kit

Keep identifiers explicit. Castle uses catalog ID `castle-excellent`, module
directory `castle_excellent`, profile `castle-excellent.v1` and revision
`castlequest-usa`. Document IDs come from the prepared workspace, not translated
UI names.

The root game `.rlj` descriptor, native profile and prepared project are
distinct:

- The source descriptor names the game/profile/revisions and asset preparation.
- Source-owned `config/game_profile.json`, where the adapter uses it, holds
  native revision/resource facts; do not keep a drifting copy in Kit.
- Kit's `src/retrolarium_kit/studio/views/<profile>.toml` supplies initial tabs.
- The created project `.rlj` owns actual documents, tabs and dependencies.

For each writable resource, define the following in the profile/codec/comments
and focused fixtures; a separate format report is optional:

| Contract    | Required facts                                                                 |
| ----------- | ------------------------------------------------------------------------------ |
| Identity    | Schema/codec version, revisions and item identity/order semantics              |
| Encoding    | Fields, widths, compression/terminators, pointer bases, bank/palette selection |
| Coordinates | Dimensions, units/origin and camera/HUD conversions                            |
| Ownership   | Source tables/files, references, aliases and other resources sharing the data  |
| Capacity    | Per-item/global arenas, object/state pools, alignment and allocation policy    |
| Operations  | Editable fields, immutable anchors, dependent resources and validation         |
| Write path  | How documents serialize into source/native data and the final ROM              |

Add game codecs under `src/retrolarium_kit/games/<game>/`, sharing reusable
platform/Core functionality only when needed. Provide extract/read -> validate
-> build independently of Studio. Check all aggregate budgets and preserve
unselected resources, including aliases of shared definitions.

Choose the supported integration mode deliberately. Flicky, Alien Soldier and
Nuts & Milk use `studio/source_games.py`. Other paths use profile
extraction/writers and generated-project builds. Do not create a snapshot
factory merely by copying another game. Prove a controlled edit is actually
serialized, not just that the unchanged assembly builds.

For source-backed adapters, verify the original input identity independently of
the assembled output. An intentional code change produces a new hash; trying to
recognize that result only as the unchanged original rejects valid source
editing. Keep normal input, snapshot and codec identity checks intact. If a
post-assembly resource writer uses an original-ROM baseline, apply reviewed
document changes while preserving independent source changes, reject conflicting
writes and enforce the supported layout/container contract. Exercise a combined
code-plus-document edit; an unchanged source alone does not test this path.

Document the boundary between root extracted assets and a Studio project's own
snapshot/documents. Snapshot preparation must not be presented as the ordinary
source build if it re-extracts assets from the original. Source refresh must
preserve compatible saved edits and report incompatible baselines.

Bind fixed profile offsets/sizes to source symbols or equivalent build-derived
facts where available. For ca65, `rltool profile tables --check` can use
`config/profile_tables.json`: byte-table entries bind by name; an entry with
`resource` compares its label/span with that resource's `file_offset`/`size`.
Include revision overrides. A negative check with an intentionally shifted
profile field confirms the binding is exercised. Do not copy asset byte tables
into source/Kit merely to make a placement check self-contained.

Use normal `rltool studio inspect`, `validate`, `build` and `verify` on the
prepared project. Maintain source/script identity and consent checks. Record any
development-only setup; it cannot substitute for acceptance of the normal
verified import flow. A new catalog entry must have exact revision hashes, an
immutable source commit and the content digest computed by Kit tooling.
Coordinate a reviewed integration ref before the final source tag if needed.

**Stage complete:** Kit recognizes each claimed revision, builds unchanged and
produces a reviewed controlled edit without the GUI.

## 4. Add the game to Studio

- Add/extend `plugins/games/<game>/src/` data/render/session/model adapters.
  Declare targets in `plugins/CMakeLists.txt` and register in
  `plugins/builtin_plugins.cpp`; use `studio_add_test` for relevant native
  checks.
- Describe rail kinds, documents and capabilities through the SDK. Use universal
  editors; extend SDK contracts for reusable missing operations. Registration
  alone does not supply a Kit codec/catalog entry.
- Use one session undo stack, coherent dirty state and save/reopen.
  Multi-document edits have atomic Undo/Redo. Build, preview and play plans use
  Kit and `sdk::Host`, with normal cancellation/diagnostics/consent.
- Resolve project-relative paths with `ProjectFile::resolve()` and save
  documents and build records with `ProjectFile::writeFile()`. Use
  `ProjectFile::directory()` for the working directory. Qt and native dialogs
  can spell the same Unicode directory differently on macOS. Include a
  [Unicode workspace run](gui_regression.md#run) in local acceptance.
- Expose implemented operations and native limits honestly. Keep text
  translatable, use shared theme/widgets, and give interactive controls stable
  identities. Check small windows, fonts/scaling and inspector/card overlap.
- Read `src/sdk/plugin.hpp`, `src/sdk/session.hpp` and
  `src/sdk/editor_model.hpp`; do not copy game mechanics into the shell or add
  private test hooks to bypass UI flows.

**Stage complete:** declared resources open and edit through normal widgets;
save/reopen, dependencies, Undo/Redo and build use the intended Kit path.

## 5. Add focused regression and local GUI acceptance

Put each test at the layer that owns the behavior. Prefer a small set covering
real codecs, capacity/reference boundaries and independent expected semantics.
Do not duplicate shared Kit checks across source repositories or add tests for
the mere existence of reports/targets. There is no test-count quota.

Public CI uses synthetic/distributable fixtures. Private ROM acceptance runs
locally using authorized inputs. Security/ACL/race suites, including general
suites containing them, run on GitHub only under the current project policy.
Inspect command/target scope before running it; do not blanket-run `make test`
or CTest just because a historical README suggests it.

Use [GUI regression](gui_regression.md) and [GUI workflows](gui_workflows.md).
Add revision tab suites under `tools/gui_regression/` and workflow entries in
`tools/gui_regression/workflows/coverage.json`. Review not-applicable operations
against actual model capabilities; do not hide missing implementation as N/A.
Demo/Playtest remain outside the current automatic GUI matrix; relevant runtime
checks are separate and do not imply full-game replay.

For each claimed revision:

1. Import and prepare normally; build unchanged and match the original full
   hash.
2. Visit every available covered editor kind and perform a fixed, valid edit
   through visible widgets. Check the intended semantics and unchanged
   neighbors.
3. Build the edited ROM. In the same live session, Undo/rebuild the original and
   Redo/rebuild the edited state. Then save, close and reopen; check persisted
   semantics and the edited build hash. Do not require undo history to survive
   closing the project.
4. Test applicable combined edits, IPS export/apply, editing tools,
   Save/Discard/Cancel, preparation cancel and ordinary build failure followed
   by successful recovery.
5. Review the first changed output and record its baseline. For a new baseline,
   obtain three independent clean runs with declared inputs/edits and compare
   final ROM hashes. Never auto-approve current output to make a test green.
6. Exercise relevant runtime paths separately when within the task's acceptance
   scope. State actual observed paths, platforms and remaining limits.

A repeated hash of the wrong edit is not acceptance. Missing ROMs, skipped
tests, inspection-only resources and pending baselines are not PASS. When a pool
is full, use a valid edit or declared preparation; do not relax native limits.
Preserve failed-run evidence locally, not a growing tracked report archive.

**Stage complete:** each declared revision/capability has evidence or a clear
exclusion; incomplete inputs/checks block the associated support claim.

## 6. Prepare coordinated PRs and final source pins

Use repository-specific branches/worktrees and preserve unrelated edits. Create
commits/pushes/PRs when authorized; a PR task includes the ordinary branch push
needed for review. Match project commit style/author identity and include once
in every Codex-created commit, including amendments:
`Co-Authored-By: Codex <noreply@openai.com>`.

Sequence changed dependencies: source/Core/Disassembler where needed, then Kit,
then Studio. Link PRs and explain temporary refs. Source publication does not
need fake earlier tags; final `source-1.0` qualification follows the
[new-project standard](source_project_standard.md). Existing source-tag
contracts stay intact.

After merge/squash, replace temporary/pre-squash refs with final published SHAs.
In Kit, review the game's catalog entry and run
`tools/pin_game_repositories.py --game <catalog-id>` after selecting its ref;
`--check` reports drift without writing. Both may fetch source archives. Tree
`content_sha256` is different from the ZIP hash. Do not rewrite unrelated games.

Synchronize all dependency representations: Kit's `.github/core-ref` and Core
dependency in `pyproject.toml`; Studio's `.github/core-ref`/`.github/kit-ref`
and build provenance. A sibling CI checkout does not prove a wheel resolves the
same dependency. Final catalog refs/tags must resolve to available source.

PRs carry code, focused synthetic fixtures, reproducible GUI declarations and
one compact validation summary. List revisions/capabilities, changed behavior,
actual checks and pending limits. Full reports, ROMs, extracted assets,
generated game documents and captures stay local. Update README/editing guidance
and [game status](game_status.md); do not generate a source-history report
bundle.

Review README from a fresh user's perspective: prerequisites and a compatible
Kit identity, exact ROM revision/name/hash, split/build/verify commands, output
paths, a short clickable source map, an intentional source-edit example, the
Studio entry point and remaining limits. Include the split overwrite warning and
the distinction between exact verification and project currentness. Keep
investigation/rewrite history out of the main setup instructions. Add portable
text/line-ending settings. AGENTS.md links to the guide and states lasting
maintenance rules; remove stale task restrictions such as "local-only" after an
authorized publication changes that state. Publication remains governed by the
current user task.

Wait for relevant CI, including GitHub-only security checks. A green source
pipeline does not establish acceptance of an untested installer/platform.
Merging, publishing source tags and publishing Studio releases remain separate
actions governed by the task's authorization.

**Done:** reproducible maintained source, reviewed resource contracts, Kit and
Studio integration, approved local GUI baselines, coordinated reviewable PRs and
accurate support limits. Report which stages actually completed.
