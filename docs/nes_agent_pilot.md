# NES agent pilot: source, assets and Studio editing

Use this bounded task to validate [the integration guide](adding_game.md) in a
future independent session with a smaller model. For example, select Luna with
high reasoning if available when that session is created. This document does not
start a session, select a game or authorize publishing. Existing source-tag
migration is deferred separately.

## Select one small case

- One NES game not already integrated, one exact authorized ROM revision.
- Prefer a small iNES image with a currently supported mapper, ideally NROM,
  straightforward CHR/assets and no extra CPU or unusual hardware.
- Choose one useful editable asset/resource kind for the first complete path,
  such as a CHR pattern sheet or palette. Level editing can follow if its format
  is understood; it is not an implicit first-pilot requirement.
- Fix input hash, source/Kit/Studio base commits, output locations, allowed
  tools, model/reasoning setting and whether any commits/PRs are authorized.

Read the current backend instructions before selecting the game. Do not bend an
unsupported mapper into a convenient profile. An existing complete integration
is a reference, not a substitute for doing the new case.

## Assignment for the independent session

Follow the [maintained-source standard](source_project_standard.md). Produce a
buildable disassembly, manifest-backed asset extraction and one real editable
resource in Retrolarium Studio. Use the existing Kit/platform/editor facilities;
add game adapters only where needed.

1. Disassemble conservatively and establish an exact unchanged rebuild. Organize
   the source and annotate the entry/render/resource-loading paths needed for
   the chosen asset. Preserve other unknown bytes honestly. A whole-ROM binary
   include or a copied original ROM as the build output does not qualify.
2. Provide an asset manifest with ranges/hashes and a repeatable split command.
   From a fresh workspace, supply only the authorized original ROM and tracked
   sources/configuration, split the private assets and assemble the same ROM.
   Previously generated source/assets must not be hidden build prerequisites.
   Also build one understood fixed-width assembly edit and one extracted-asset
   edit separately. Each must reach the output; exact verification must reject
   it, then pass again after restoration. Ordinary builds must not re-split and
   silently erase edits. Follow the integration guide's
   [maintained build checks](adding_game.md#make-the-maintained-build-usable-before-integration).
3. Add the descriptor/profile, native resource codec/build integration and Kit
   view declaration needed for this resource. The ordinary Studio session uses
   existing universal editors through the normal game/project adapter.
4. Open the project in Studio, select the resource and change one fixed value
   through visible widgets. Build through Studio. Decode/inspect the resulting
   asset independently of the GUI to show the intended semantic edit and
   unchanged unrelated content. Record original and changed full-ROM hashes.
5. In that same live session, Undo the edit and build: the full ROM must return
   to the original hash. Redo and build must restore the edited hash. Save,
   close and reopen; the edited value must persist, and another build must match
   the edited hash. Test Undo/Redo before closing; persisted undo history is not
   a requirement of this pilot.

The build must actually assemble the maintained source. If the supported Kit
mode applies a native resource writer after assembly, document that stage and
verify its resource ownership. Editing only a generic raw-ROM view without the
declared source/project integration does not satisfy this task. A separate
Tkinter/editor application is not a deliverable.

## Success criteria

| Check        | Evidence required                                                                                             |
| ------------ | ------------------------------------------------------------------------------------------------------------- |
| Source       | Tracked assembly/configuration plus the supplied ROM can reproduce the complete original image exactly        |
| Source edits | An intentional assembly edit reaches the ROM, is rejected by exact verification, and can be reverted exactly  |
| Split assets | Fresh asset extraction is repeatable and required payloads are correctly consumed by the build                |
| Asset edits  | An extracted-asset edit reaches the ROM without implicit re-extraction; restoration returns the original hash |
| Studio       | The declared resource opens and edits through normal widgets, saves and reopens correctly                     |
| Edited build | Studio produces a new ROM containing the intended resource change; unrelated semantics remain unchanged       |
| Undo         | Reverting the edit and rebuilding reproduces the complete original ROM hash                                   |

All checks in the table are required for pilot success. Opening a document,
emitting assembly, showing a proposed command or reporting a changed hash alone
is insufficient. Missing tools/ROMs or an unexecuted GUI step remain incomplete;
do not report PASS from the model's own description of its work.

One witnessed local end-to-end run establishes the pilot's functional result. It
does not approve a permanent GUI baseline or a `source-1.0` release. When
promoting the game into the maintained regression matrix, apply the full guide:
review the candidate baseline, obtain three clean repeats and cover the declared
revisions/capabilities. Do not import every historical test into this pilot.

## Keep the pilot small and reviewable

No complete engine annotation, report bundle, format encyclopedia, historical
milestones, relocation framework or audit-target collection is required. Put
essential asset facts beside the profile/codec/source. Add only focused checks
for the implemented path and use a local GUI scenario where the driver supports
it. Do not bypass source consent/verification to claim normal import acceptance;
record the explicit development setup and any acceptance still pending.

Run with private ROMs locally. Keep ROMs, extracted payloads, generated
projects, captures and full reports out of Git. Security/ACL/race suites and
general suites containing them run on GitHub only. Inspect local test command
scope first. No commits, PRs, tags, releases or additional agents are implied by
this pilot; follow the actual task's authorization.

The reviewing session checks the diff and actual build/GUI evidence rather than
accepting a self-reported completion. Record briefly where the model needed
clarification or manual help and amend the guide/template at those points. Keep
that feedback to a short summary, not a new benchmarking/report infrastructure.

Handoff: changed files, commands actually run, three hashes (original, edited,
Undo), the semantic edit, local evidence paths, manual interventions and pending
limits. Include model/reasoning and actual checkout identities so the exercise
is reproducible. A successful pilot demonstrates the selected path only.
