# Constrained room generation (draft for discussion)

Status: proposal only. No generator integration, training, model publication or
change to the upcoming release scope is authorized by this document. Agree the
plan with the user before sending the implementation handoff.

## Proposed first slice

Audit the existing private Castle and Doraemon World 3 experiments, then
implement one ordinary Castle room end to end. Extend that contract to both
Castle revisions and Doraemon World 3. Treat Solomon and SMB as subsequent game
adapters with their own mechanics, data and model-readiness audit.

Existing Castle experiments include recipe/composition and spatial models; their
checkpoints are roughly 25 KB to 3.2 MB. Doraemon has an approximately 1.1 MB
baseline checkpoint plus a newer non-neural authoring workflow. Small weight
files do not establish readiness for constrained editor generation. The audit
must distinguish neural inference, graph/grammar generation and curated replay.
A non-neural fallback must not be presented as AI inference.

## User flow

1. Select the current room, or a supported editable region.
2. Show neighboring edge strips and current openings. By default neighbors are
   read-only and supply boundary constraints.
3. Mark/lock passage spans, typed doors, colors, vertical openings and fixed
   cells/objects. Show contradictions before starting inference.
4. Choose Generate layout. Offer the required optional model/backend download on
   first use, showing its actual download and installed sizes.
5. Show a candidate preview; do not silently modify the project.
6. Optionally choose Place existing objects against that candidate layout.
7. Apply a valid proposal as one undoable transaction, or cancel/discard it.

Generate layout and Place objects are independent operations. If layout is
applied first, a later accepted object placement is another undoable command. If
both are composed in the preview, Apply commits the combined edit once. Existing
objects must fit an applied layout; avoid saving an intermediate invalid state
merely because object placement has not been run yet.

A background request is tied to a fingerprint of the current project data. If
the user edits that data during generation, do not overwrite newer edits with
the old proposal. Cancellation leaves project data unchanged.

## Boundary and ownership contract

Use the game's actual coordinate units, player collision probes, entry/exit
positions and representable native tile/object encodings. Matching a painted
edge is insufficient when the arrival position is blocked.

Hard constraints include:

- selected editable owners/cells, read-only context and all locked anchors;
- passage side, span, direction and neighbor pairing;
- door type/color and the game-specific logical gate/state relationship;
- ordinary versus conditional/destructible barriers and their event identity;
- player clearance and required connection endpoints;
- object inventory, native capacity and all shared allocation limits.

Generation must not change anything outside the declared edit scope. An edge
edit conflicting with an unchanged neighbor is refused or offered as an explicit
paired-boundary edit. The preview names both affected rooms. Applying that pair
is atomic and undoable; the neighbor's interior remains read-only. Do not invoke
a whole-world generator and crop its output to fake a local edit.

Shared definitions/areas need ownership-aware handling. Do not mutate a reused
metatile or area and thereby alter unselected rooms. Allocate only genuinely
free supported slots, or report a capacity conflict. A whole-ROM byte offset may
move during assembly; the required invariance is unchanged unselected game
data/semantics and a valid native serialization.

## Game-specific behavior

### Castle Excellent / Castlequest

Use typed paired doors, matching colors and passage geometry, including upward
and downward connections. Keep the original entry/door-opening semantics and key
usage; do not replace them with a generic flood-fill rule. Preserve protected
mechanisms/plot fields. Reuse the Kit's bounded original-mechanics oracle only
within its documented supported subset.

Begin with ordinary rooms. Global key/door progression, movable objects and
mechanisms can require checks beyond local connectivity. Do not certify a whole
castle from one-room tests or call a timed-out search proof of failure.

### Doraemon World 3

Reuse the current graph, native packing and collision/quality adapters. Preserve
openings on both sides of each seam. Paired destructible walls must agree in
geometry, condition/tool and persistence semantics. Audit the engine state
linking first: merely drawing the same wall in two rooms does not prove that
destroying it from one side updates the other side.

Keep event/boss/bonus rooms and event schedules fixed in the first version. Do
not edit the frozen experiment overlay or immutable review records. The newer
authoring workflow and its audits are the implementation reference. Map the
checkpoint's original packing vocabulary to the current document explicitly;
incompatible definitions must not be silently scored as old IDs.

### Solomon's Key

Treat the level as a puzzle room rather than assuming Castle-style neighboring
doors. Preserve/lock player start, key, exit and protected mechanics. Validate
native limits and account for block creation/removal, jumping and enemies.
Connected empty space alone does not establish puzzle solvability. Audit
model/data availability and the needed mechanics oracle before promising AI room
generation or automatic full-puzzle validation.

### Super Mario Bros.

Select an area/document and horizontal interval, with context beyond both ends.
Account for floor/platform heights, jump approaches and exits, pipes,
checkpoints and source area sharing. Show other courses using a shared area.

Generate native editable objects/macros, not an arbitrary unencodable tile
bitmap. Lock objects spanning the selection boundary, or explicitly expand the
selection; split them only when proven equivalent and representable. Check the
real global object/enemy pools before Apply. Do not silently expand the ROM or
edit other levels to fit a candidate.

## Place existing objects

Default to preserving the exact existing inventory: stable identities, counts,
types, colors, parameters and event associations. Change positions only. Respect
user-pinned objects and boundary gates; do not recreate protected doors or story
objects as random content. A neural placement heatmap may rank positions, while
the game adapter enforces valid assignments.

Check collision sizes, support, overlaps, exits, pickups and the supported
route/progression rules. Do not silently add enemies, remove keys or change
properties to make validation pass. Failure leaves the previous proposal or
project intact, with a specific conflict reason.

## Optional model delivery without installer bloat

- Bundle only the small UI/protocol, compatibility catalog and validators.
  Weights, training data and heavyweight ML dependencies stay out of the normal
  installer. Existing models use Python stdlib or NumPy; do not add PyTorch/CUDA
  as an assumed requirement.
- Consider a shared optional CPU backend plus per-game weight assets in a
  separate versioned model-release repository. Audit an optional NumPy worker
  against a compact native inference implementation before choosing one.
- Record game/profile/vocabulary compatibility, model format/version, exact
  asset hash, compressed/installed sizes, backend version and OS/architecture
  requirements. Use fixed release assets rather than a mutable latest model.
- Download only on explicit AI use, cache in user-writable application data,
  verify before publishing the cache entry, and support cancel/removal. Do not
  install dependencies into a user's global Python.
- Model artifacts contain weights and reviewed metadata, not ROMs, extracted
  art/audio, training rooms or private acceptance reports. Audit the existing
  checkpoint contents/provenance before approving public distribution.
- Keep ROM/project data and inference local. Opening or building an already
  generated project must work offline and without the model/runtime present.
- Base Studio compatibility does not establish ML backend compatibility on
  XP/Win7 or High Sierra. Report supported backends explicitly; do not disable
  ordinary editing when an optional backend is unavailable.

## Validation and reproducibility

The model proposes/ranks candidates; game-owned validators remain authoritative
for hard constraints. Separate those guarantees from route/puzzle evidence. Use
distinct results for valid, contradictory, unsupported and inconclusive bounded
checks. A timeout is not a proof of unreachability.

Record a generation recipe with input/profile fingerprint, selected owners,
constraints, inventory, seed, model/backend versions and hashes. Store the
accepted semantic delta as well: replay must not require neural inference or
assume floating-point inference is bit-identical across every backend/OS.

Acceptance includes unchanged data outside the mask, paired-edge and color
consistency, conditional barrier state, exact inventory, allocation limits,
cancel/Undo/Redo/save/reopen, stale proposal handling, offline/no-model usage,
and bounded CPU/memory/time behavior. Prove that the chosen neural provider
actually affects proposals; do not silently substitute unrelated randomness.

Synthetic contract/UI cases can run in public CI. Real-ROM/model generation,
reviewed recipe replay and final ROM hash comparisons run locally. Security,
archive/download/ACL/race suites run on GitHub only. No automatic baseline
approval, training, emulator run or publication is implied by an audit task.

## Handoff sequence

1. Read-only inventory of private code, model cards, capabilities, formats,
   vocabulary, sizes, dependencies and reuse limits; preserve frozen records.
2. Agree one model/backend and a typed boundary/object request contract.
3. Implement/test a headless single-room Castle path in Kit, then its Studio
   preview/Apply/Undo flow and optional model delivery.
4. Complete Castle revision coverage, then Doraemon World 3 with independent
   seam/barrier audits and local GUI/hash acceptance.
5. Design Solomon and SMB adapters after their representation and mechanics
   audit; do not treat Castle/Dora weights as interchangeable game models.

Use the [game integration guide](../adding_game.md) for layering, dependency
pins, evidence and coordinated PRs. The private source locations are supplied in
the authorized task handoff, not in this public-facing proposal.
