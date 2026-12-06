# Game integration and annotation task template

Copy and fill this assignment. Follow [Adding a game](adding_game.md) and the
[maintained-source standard](source_project_standard.md). Select a full
integration or a bounded subtask; do not carry out unrequested stages. For the
smaller first exercise, use the [NES pilot acceptance](nes_agent_pilot.md)
rather than claiming full integration/release readiness.

## Inputs and ownership

- Game / console / canonical game ID / module / profile IDs:
- Target revisions and exact input hashes:
- Source, Kit, Studio and other necessary checkouts/branches/base commits:
- Local authorized ROM directory (keep personal paths out of public PRs):
- Existing source origin and documented exact-rebuild command:
- Owned modules/address ranges and revisions; other dirty work to preserve:
- Resource kinds to support and explicit exclusions:
- Scope: full integration / NES pilot / reconstruction only / annotation only /
  named adapter:
- Delegation, commit/push/PR and publication authorization already given:
- Allowed dependencies/emulator use, platforms and resource/time limits:
- For a pilot: model/reasoning setting, selected resource and declared
  interventions:

For a new game, meet the maintained-source standard from the start. The first
qualified source tag is `source-1.0`: this game's first source release, not the
old reconstruction research tier. Publish it only if authorized and acceptance
is complete. Existing repositories retain their tags and release sequence.

## Work sequence

1. Read checkout instructions, inspect current source/adapters and confirm
   ownership. Report missing inputs or unsupported mapping/toolchains; continue
   independent authorized work without guessing those facts.
2. Use suitable existing source, or bootstrap conservative source through the
   supported disassembler. Rebuild every intended revision byte for byte before
   annotation. Record complete input/output hashes, source identity, toolchain
   and command. Qualify the ordinary build with one fixed-width source edit and
   one extracted asset edit: each reaches the output, exact verification fails
   for the edit, and restoration returns the original hash. Use a fresh
   tracked-file export; splitting overwrites assets and must not run implicitly
   during build.
3. Map owned routines, RAM, tables, pointers and revision differences. Annotate
   confirmed behavior with useful symbols/comments; keep hypotheses explicit.
   Preserve emitted bytes and comply with the shared 40-character label limit or
   justified required-name exceptions. Do not regenerate over accepted edits.
4. Deliver a reviewable annotation diff and the resource facts needed for
   integration. The integrating agent reviews it before changing codecs/UI. Do
   not launch more agents unless delegation is authorized; divide ranges and
   files to avoid ownership conflicts.
5. For integration, establish native resource contracts: fields/units, encoding,
   pointers, ownership/aliases, identity/order, dependencies and capacities. Put
   facts in profile/codec/comments and focused fixtures; lengthy separate
   format/RAM/subsystem reports are not required.
6. Implement extract/validate/build in Kit and prove unchanged plus controlled
   edited outputs. Add descriptor/profile/views/catalog support with verified
   source identity. Change Core/Disassembler only for needed reusable behavior.
   Distinguish exact ROM verification from Studio artifact currentness. Check
   profile placement against build symbols where applicable, plus a combined
   source/document edit that preserves independent changes and detects
   conflicts.
7. Add Studio plugin/models using existing editors and Host/session contracts.
   Verify atomic Undo/Redo, save/reopen, correct previews, limits and scaling.
8. Add scoped synthetic checks and applicable local GUI scenarios for every
   intended revision/tab/workflow. Review changed outputs and obtain three clean
   runs for new baseline hashes. Report skipped/incomplete work honestly.
9. Prepare related PRs if authorized. Synchronize final
   source/catalog/dependency pins after merge/squash, wait for relevant CI and
   describe support limits. Do not infer tag/release/merge permission from PR
   preparation.

## Avoid historical scaffolding

Do not recreate historical reconstruction milestones, Tkinter editors or Ghidra
regeneration/rename ledgers, exhaustive report bundles, audit target collections
or arbitrary test-count quotas. Keep only current build/editor dependencies and
checks addressing real behavior. Do not remove existing coverage or rewrite
published tags under this new-project policy.

The source directory is maintained directly. Exact rebuilds, understood writable
resource contracts and editor regression evidence remain required; less
paperwork does not relax them. An unrelated unknown engine routine need not
block a well-defined resource. Unknown ownership/encoding inside it does.

## Evidence and handoff

Provide one compact summary with:

- Changed files and owned ranges; confirmed facts versus remaining hypotheses.
- Revision input/output hashes and exact-build commands/results.
- Resource/codec/profile facts and native limits, next to maintained code/docs.
- GUI scenario IDs, reviewed changed hashes and actual run status where in
  scope.
- Tests actually run, skipped or pending; observed runtime/platform scope.
- Related PRs, temporary/final source and dependency refs, outstanding blockers.

Annotation-only work ends with reviewed source and exact-build evidence; it does
not need a plugin, GUI runs or publication. Full integration additionally needs
the Kit/Studio/GUI/PR criteria above. No automatic baseline approval or merge.

Private ROMs, extracted payloads, generated game documents, captures, weights
and full reports stay out of Git. Under the current project policy,
security/ACL/race and broad suites containing them run only on GitHub. Inspect
target scope before local execution. Public CI uses synthetic/distributable
fixtures.

Match project author identity/style. Every Codex-created commit, including an
amendment, contains exactly once: `Co-Authored-By: Codex <noreply@openai.com>`.
