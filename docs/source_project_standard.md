# New game source projects: maintained-source standard

New game repositories start with annotated assembly as the source of truth,
Retrolarium Kit for builds and Retrolarium Studio for editing. This keeps the
maintenance approach established in the historical Source Reconstruction 3.1
projects, without inheriting their release numbers or recreating their earlier
research milestones. The full sequence is in [Adding a game](adding_game.md).

This is the default for new projects. Existing repositories and their historical
tags retain their own contracts. Applying this standard does not authorize
deleting existing files, tests, tags or tools.

## Source release tags

| Situation                            | Policy                                                                                                                                        |
| ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Work in progress                     | Use a branch/PR and describe pending acceptance. Do not label unfinished work as a qualified source release.                                  |
| First accepted release of a new game | Tag `source-1.0`: the first maintained source release of that game, already meeting this standard.                                            |
| Later source release                 | Advance that game's source version for an actual reviewed release, for example `source-1.1`. Do not mint a tag for every task.                |
| Existing game                        | Preserve published `source-reconstruction-*` tag names and meaning. Never move a published tag or automatically restart its version sequence. |
| Catalog                              | Pin an immutable source commit and its actual content digest; a tag names that same commit, rather than replacing either check.               |

`source-1.0` is a repository release number, not an annotation/quality tier. It
does not mean the old `source-reconstruction-1.0` research milestone. There are
no missing earlier releases to manufacture. Every qualified source release must
truthfully state its revisions, editable resources and checks; a tag alone does
not establish full annotation, gameplay equivalence or every-platform support.

These are separate version spaces:

- `source-1.0`: the first accepted release of one new game's source repository;
- a Studio/Kit version: a release of that application/package;
- profile/document/schema versions: serialized contracts, changed when those
  contracts change.

Do not reset a profile schema or change Studio's version to match a source tag.
Creating/pushing tags or publishing a release requires the task's authorization;
preparing a PR is not permission to publish one. For a future
existing-repository naming migration, agree the mapping separately; do not
silently create aliases or rename historical releases under this new-project
policy.

## Required maintained content

1. **Real source.** Organized, annotated assembly with revision entry points,
   meaningful supported symbols, native layout/linker configuration and explicit
   unknowns. Known references needed for editing/relocation are symbolic or
   deliberately fixed with an explained reason. A whole-ROM binary include is
   not a reconstruction; manifest-backed extracted payloads are normal.
2. **Exact builds.** Every declared supported revision rebuilds byte for byte
   from its own hash-matched private ROM. Reconstruct secondary CPU programs
   when claimed; do not disguise an unanalyzed binary as annotated source.
3. **Private assets.** A manifest records original ranges/hashes and extraction.
   ROMs, extracted art/audio/data, generated projects and build output are
   ignored. Source origin, relevant notices and dependencies are stated.
4. **Editor contract.** The root game `.rlj`, the supported build mode and
   `config/game_profile.json` where that adapter uses it describe the native
   resources/revisions. Kit owns codecs and its view template; Studio owns its
   game plugin. Each writable resource has known ownership, units, references,
   capacity and a validated write/build path.
5. **Small build interface.** Help, asset preparation, build, exact
   verification, verification of declared revisions, lint/format and Studio
   preparation/build checks have documented commands. Prefer shared Kit tooling
   to local copies.
6. **Relevant regression evidence.** Unchanged builds, controlled edits,
   save/reopen/Undo, applicable editor workflows and reviewed final ROM hashes
   are covered in the appropriate source/Kit/Studio layer. Use synthetic public
   fixtures and local private ROM acceptance. There is no required test count.
7. **Short maintenance instructions.** README states setup, revisions, commands,
   editor entry point and remaining limits. AGENTS.md states the direct-source
   workflow and links to the integration guide. Keep only the reference facts
   someone needs to maintain the source or edit a resource.

This standard defines maintained-source/editor readiness independently of the
release number. Acceptance of an integrated game additionally requires its
promised Kit/Studio capabilities and GUI matrix; the source tag is not a
substitute for that evidence.

## Do not recreate the research-era deliverables

New projects do not need these merely to imitate historical
`source-reconstruction-1.x`/`2.x` research releases:

- preliminary source tags and staged releases for already superseded workflows;
- permanent Ghidra regeneration, symbol-renaming ledgers or a chain of reports
  that must be replayed to maintain ordinary assembly changes;
- complete engine encyclopedias, a separate document per binary table, or
  resolved-unknowns archives containing the investigation history;
- standalone Tkinter editors, parallel GUI implementations or format-specific
  authoring tools duplicating Kit/Studio;
- large audit/benchmark/debug-export target collections, historical emulator
  integrations or hundreds of tests whose purpose was one-time research;
- generated galleries, source dumps, captures and acceptance report bundles in
  the maintained source tree or release assets.

Disassembler analysis is a bootstrap/research tool. After handoff, direct edits
to the accepted assembly must survive: an automatic regeneration must not
overwrite annotations. Keep a generator only when it remains an actual build
dependency or a deliberately supported authoring contract, not as ceremonial
proof that the original disassembly can be re-created.

This is a rule for creating new work, not permission to remove existing
coverage. If a correctness question needs a targeted test or a short format
note, add it; if that test belongs in Kit, do not duplicate it in every source
repository. Relocated builds and runtime movies are added where they verify a
claimed behavior. Neither a relocation pipeline nor a longplay becomes a
universal quota. Report the observed runtime scope accurately.

## Keep resource facts, reduce paperwork

An editable format still needs enough information to implement and review its
codec: fields, widths/order, pointer bases and bank mapping, coordinate units,
compression/terminators, shared owners and limits. Put it in the profile, codec
docstring/source comments and focused fixtures. A short existing editing guide
can explain user-visible constraints. A separate `docs/data_formats.md`, RAM
encyclopedia or subsystem report is not required when it duplicates those facts.

Keep unresolved facts that affect writing/building visible near the affected
code or in one short list. Do not mark an editable contract complete while its
pointer ownership or capacity is guessed. Do not require unrelated engine
research before shipping a well-defined resource.

For source lint, use Kit's configuration for the dialect. New semantic labels
follow the current shared limit of 40 characters; preserve required external
names with the linter's documented, justified exception mechanism where needed.
Formatting or renaming must never explain away a changed ROM.

## Compact repository surface

An illustrative layout, adapted to the game's actual assembler/build mode:

```text
README.md, AGENTS.md, .gitignore
<game>.rlj
src/                         annotated assembly and revision entry points
config/                      native layout, lint and game profile as applicable
assets/manifest.json         extraction facts; extracted payloads are ignored
scripts/                     only necessary build/extraction helpers
tests/                       focused source-specific checks, when needed
docs/                        short editing/build notes only where useful
```

Typical commands are `make help`, `split`, `build`, `verify`,
`verify-revisions`, `studio-check`, `lint` and `format`. Keep an equivalent
native command if Make is not the project's interface. `hooks` and `clean` are
ordinary conveniences. `test`, `build-relocated`, `test-full`, `golden` and
special audit targets are not required merely because old projects have them. Do
not create empty placeholder targets. `verify-revisions` must distinguish
missing inputs from verified revisions, even if a local convenience mode checks
only present ROMs.

`build` consumes current maintained source and extracted assets. It must not
silently run extraction or substitute a fresh Studio snapshot. `split` warns
that it overwrites asset edits. Exact `verify` compares against the original
image; Studio `verify` checks project/artifact currentness and may accept a
deliberately edited ROM. Keep those guarantees and command names distinct.

Qualify the build with one intentional source edit and one extracted-asset edit,
in addition to an unchanged rebuild: each edit reaches the output, exact
verification rejects it, and restoration reproduces the original hash. Use a
fresh tracked-file export/clone to exclude hidden generated prerequisites. The
[integration guide](adding_game.md#make-the-maintained-build-usable-before-integration)
describes the checks and the source/document merge boundary.

For fixed native layouts, bind applicable profile spans to assembled symbols and
check drift. Preserve existing input/snapshot/codec identity checks while
allowing intentional source changes. Do not require the assembled edited image
to have the original input's hash. Keep essential debugger outputs and portable
text settings; maintained code belongs in `src/`, generated payloads/outputs in
ignored paths.

## Catalog and release metadata

After coordinated source/Kit/Studio acceptance, use the final source commit for
the catalog's `commit` and compute its `content_sha256` through Kit's catalog
maintenance tools. If a source tag is published, catalog `ref` can be
`tags/source-1.0`; an integration PR can explicitly pin a reviewed commit while
that tag is still pending. Reconcile all refs after merge/squash. Do not publish
an unavailable or pre-squash commit as the final source pin.

The optional legacy `rltool studio check --release <manifest>` validates
migration-era release metadata, including a nonempty `removed_authoring` list. A
new project that never had standalone editors must not invent removals to
satisfy it. Such a manifest is not a required new-project deliverable. Use the
normal descriptor/project checks; if a consuming workflow really requires new
metadata support, propose the small Kit/workflow change separately. Do not
silently disable an existing repository's release gate.

Keep release notes concise: exact supported revisions, maintained editor
capabilities, build instructions and known limits. Do not fabricate historical
release notes for skipped source milestones.

## Suggested AGENTS.md entry for a new source repository

Adapt this small entry to the actual game and its commands:

```text
This project follows the maintained source-project standard. Its first
qualified release uses source-1.0, independently of historical research tiers.
Annotated assembly is authoritative; do not regenerate over hand-edited source.
Do not recreate historical source-reconstruction milestones, standalone
Tkinter editors, broad reports or audit-target collections for integration.
Keep exact rebuilds for every declared revision and the resource contracts
needed by Kit/Studio. Prefer shared Kit tooling and focused checks.
Keep private ROMs, extracted payloads and local reports outside tracked files.
Follow the current user/task authorization for delegation, publishing and tests.
Security/ACL/race suites run on GitHub only under the current project policy.
Every Codex-created commit includes exactly once:
Co-Authored-By: Codex <noreply@openai.com>
Integration guide: https://github.com/Retrolarium/retrolarium-studio/blob/main/docs/adding_game.md
```
