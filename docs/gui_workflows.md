# Local GUI workflow regression

The workflow matrix extends the existing per-tab GUI scenarios. It retains every
game and exact revision in the selected Kit catalog and declares thirteen checks
for each revision. The original tab suites and their reviewed baselines remain
separate. Demo and Playtest are outside this matrix.

The public declarations are `tools/gui_regression/workflows/coverage.json` and
its scenario JSON files. They contain fixed edits and source/input pins, never
runtime PASS results. An implemented recipe is not proof that it has run.

## Nuts & Milk Japan

Ten workflows apply. The combined recipe edits Stage 03, a CHR tile and a music
note. The editor recipes fill a connected region of 47 pixels and delete a fruit
from Stage 01. The level model has no object clipboard, motion frames have fixed
order and note timing is read-only. The matrix records these three limits with
source hashes so model changes trigger review.

## Checks

| Group                         | Required evidence                                                                                                                                                |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Untouched build and edit/Undo | Three fresh builds: exact original, reviewed edit, exact original again; reopen the original state.                                                              |
| Combined edits                | Fixed level, graphics and music edits in one project; verify every edit after navigation and reopen; compare the combined ROM baseline.                          |
| IPS export                    | Use File/Create patch and the file/confirmation dialogs; independently apply the exported IPS to the exact original and compare every byte with the fresh build. |
| Editor operations             | Fill, delete, copy/paste, adjacent frame reorder, note duration, wherever the native model supports the operation.                                               |
| Unsaved close                 | Separate Save, Discard and Cancel scenarios; verify exact reopened state. Cancel retains the same dirty session before saving.                                   |
| Source cancellation           | Cancel actual active preparation using the toolbar, observe the cancelled process, then reopen normally and complete the original/edit/Undo workflow.            |
| Build recovery                | Make an ordinary output-write failure, retain its diagnostic, remove the isolated fixture and build successfully without losing the edit or reusing an old ROM.  |

Fill checks a fixed four-connected multi-pixel region, its count and digest, all
unchanged pixels, Undo/Redo and reopening. Deletion checks the exact source
object, any explicitly declared index renumbering and every remaining object and
cell. Frame reorder reads every frame through the real frame buttons and checks
the two adjacent slots plus all other frames after Undo/Redo and reopen. Frame
evidence includes the canonical RGBA image hash and frame identity. The recipe
declares whether identities belong to fixed slots (SMB) or move with their
content (Flicky); either behavior must match the full reopened sequence.
Note-duration scenarios use Shift-drag, pin the original pitch, require a
length-editable note, and pin any coupled changes to later note starts or shared
timing data.

Castle Excellent's object clipboard scenarios use the actual Copy/Paste
shortcuts. The driver snapshots clipboard formats in memory and restores them
when its own copied data still owns the clipboard. If another application copies
newer content, the driver preserves that newer content. Previous user clipboard
contents are never written to a report.

Copy/Paste uses the system cursor to target its fixed cell. Keep the local
interactive desktop unlocked and allow pointer movement for these checks. The
driver moves and verifies the actual pointer before sending the platform's
standard Paste shortcut. Qt's simulated mouse events alone may leave the OS
cursor unchanged. An unavailable input desktop remains a failed/incomplete
attempt; it does not qualify for a baseline approval or a runtime PASS. On
Windows, unavailable input-desktop access fails before preparatory document
edits. The report records the Qt platform and native cursor error; the driver
does not change desktop permissions or antivirus settings.

On macOS, the GUI driver moves the pointer with Core Graphics and records the
return code in `paste_pointer.macos_cursor_move_error`. The driver checks the
actual cursor cell through Qt before Paste, just as on the other platforms. A
successful move request alone does not qualify the test.

Both original Castle revisions fill their object and saved-state pools. Their
Copy/Paste recipe therefore declares `delete_before_paste`: a fixed deletion
through the real GUI, with exact remaining-state and Undo/Redo checks, followed
by copying a preserved source object and pasting it at a fixed free position.
The auditor verifies the original state, the prepared state and the final copy;
an undeclared or skipped preparation fails. No object limit is changed.

## Local execution

Build the opt-in driver as described in [GUI regression](gui_regression.md). Use
a source checkout of Kit matching the scenario pins. Set the Qt runtime
environment as for the normal Studio build. The runner works with the existing
cross-platform Qt driver and recognizes MSVC configuration directories.

On Linux, use a local X11 desktop (including a dedicated Xvfb display with a
window manager) and export its `DISPLAY` and `XAUTHORITY` before starting the
runner. Use the `xcb` Qt platform; `offscreen` does not establish the system
pointer required by Copy/Paste. Keep the runtime directory private to the test
user. A local VM can host this desktop and its private inputs; it must not send
ROM-dependent evidence to CI. File dialogs receive the exact path through the
standard Paste shortcut, with the previous clipboard restored immediately;
filename-completion popups are dismissed before clicking Open or Save.

```powershell
python tools/gui_regression/run_workflows.py `
  --roms "C:/private/roms" `
  --studio build/gui-native `
  --kit ../retrolarium-kit `
  --out "C:/private/gui-runs" `
  --case smb1_ju_roundtrip `
  --repeat 3
```

Without `--case`, all currently implemented matrix recipes are scheduled.
`--check` and `--game` select declared checks or catalog games; filters may be
repeated. Unknown selectors fail before launching a child. Undeclared scenarios
and missing implementations remain visible in the full coverage report even when
the selected batch passes. A batch PASS describes only its selected runs.

For offline preparation, add `--source-archives C:/private/sources`. Each
archive must be named `<repository>-<commit>.zip` using the exact source pin.
Kit still checks the unpacked source content and script verification; this
option does not bypass source verification or the normal consent dialog.

Each repetition creates a distinct isolated home and project. The default is
three repetitions. They are independent attempts, not automatic retries. The
batch stops on the first FAIL or missing input, retains the report and does not
silently restart that attempt. A candidate with no approved output baseline
returns BASELINE_PENDING, never PASS. Different repeat hashes fail the batch.

The build-recovery fixture is an empty directory at the exact output filename
inside the isolated project. The driver validates that path, removes only its
own previous output file, and later removes only that empty directory
non-recursively. It changes no permissions, scripts or antivirus settings.

## Audit the entire catalog

The read-only auditor starts no GUI and re-reads existing evidence and ROM
artifacts. Supply any number of prior local run roots with `--reports`:

```powershell
python tools/gui_regression/workflow_matrix.py `
  --kit ../retrolarium-kit `
  --roms "C:/private/roms" `
  --reports "C:/private/gui-runs" `
  --out "C:/private/gui-coverage"
```

The local JSON/HTML report keeps every required check and revision. It exposes
NOT_IMPLEMENTED, BASELINE_PENDING, RUNS_REQUIRED, PASS and reviewed
NOT_APPLICABLE entries. Missing and ambiguous exact inputs remain explicit.
Historical FAIL attempts remain listed even after later successful runs. Three
distinct verified projects with readable matching artifacts are required for
each PASS; duplicate reports of one project count once.

Only editor operations can be NOT_APPLICABLE. Such a decision needs an explicit
reviewed native-capability reason and hashes of current native source evidence.
Changed evidence invalidates the decision until reviewed again. NOT_APPLICABLE
is never a runtime PASS, and common workflows cannot be excluded this way. A new
catalog revision or changed input/source pin requires an explicit matrix update
rather than silently reusing another revision's test.

## Baselines and private data

Before a new changed baseline is approved, independently predict the intended
resource and ROM changes. Review screenshots, the complete edited/reopened
resource state, unrelated data and exact ROM differences. Require three clean
candidate runs with the same hash, then approve that literal SHA-256 explicitly
using the
[manual baseline procedure](gui_regression.md#approve-a-baseline-manually). The
runner never approves, learns or updates output hashes automatically.

ROM-dependent execution is local only. Do not upload ROMs, extracted resources,
source snapshots, generated projects, built ROMs, IPS patches, screenshots or
reports to Git or CI artifacts. The batch runner refuses a CI environment;
public CI may run only the ROM-free functional infrastructure tests for this
matrix. Security and race suites are separate and must not be included in the
local workflow command. An antivirus interruption remains a failed/incomplete
attempt; do not infer a cause from an exit code alone or change protection
settings from the runner.
