# Local maintained-source GUI acceptance

Use [the catalog matrix](gui_regression.md) for normal acceptance.
`tools/gui_regression/run_source.py` opens a prepared project from a supplied
checkout. It shares the Nuts & Milk recipes with the catalog, but its results do
not count as Open ROM coverage.

Build `retrolarium-gui-regression` with `-DRETROLARIUM_BUILD_GUI_REGRESSION=ON`.
Use a matching current Kit checkout and your own exact Japan ROM:

```sh
python tools/gui_regression/run_source.py --source /path/to/nuts-milk-source --rom /path/to/private.nes --studio /path/to/build --kit ../retrolarium-kit --out /path/to/private-runs --mame /path/to/mame
```

Use `--case nuts_milk_jp_music` to select one case. `--toolchains` optionally
selects an existing local assembler cache. Outputs must be outside the supplied
source checkout; inside another Git checkout they must be below its build/
directory. Real-ROM runs are local; ROMs and resulting evidence stay out of Git.
Security, ACL and race suites run only on GitHub.

The Nuts & Milk Japan suite contains nineteen recipes: CHR pixels, title screen,
palette aliases, actor motion, stage timers, bonus-mode parameters, actor
configuration, collectible movement and type, music preview, terrain and MAME
Playtest. Each recipe gets a fresh source copy and a newly prepared project. All
editing, Undo/Redo, Save, close and reopen use real Qt widgets. Five fresh ROM
builds prove the original, edit, Undo, Redo and reopened states. The runner
rehashes retained ROMs independently and compares the entire original/Undo and
edit/Redo/reopened images. Recipes may additionally pin changed byte offsets and
an expected final SHA-256. Music checks render PCM without device output;
automated MAME runs use `-sound none`, while ordinary Studio playback remains
audible.

Each local run records source-file hashes, selected Kit source-file hashes, the
recipe hash, GUI executable identity before/after, preparation logs, native
results, screenshots and retained ROMs. `summary.json` reports each case. Native
screenshots are evidence to review, not substitutes for semantic and ROM
assertions.

The runner returns 0 when all selected cases match their approved hashes, 1 for
a failure, 2 for missing input or invalid arguments, and 3 when a completed case
still needs baseline review. Running a case never updates its baseline.

There is no recorded Demo stream in the currently understood Nuts & Milk engine.
Unknown actor roles and fixed music timing remain explicit limits.
