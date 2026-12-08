# Local maintained-source GUI acceptance

`tools/gui_regression/run_source.py` exercises a supplied game source checkout
before it has a published catalog identity. It complements the pinned catalog
matrix; it does not add a downloadable game or change that matrix's acceptance.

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

Return codes are 1 for a failed case, 2 for missing/wrong ROM and 3 for
completed functional checks awaiting baseline qualification. Invalid CLI
configuration also returns argparse's code 2. Initial recipes retain
`expected_sha256: null`; three independently reviewed clean runs and explicit
baseline approval are still required. This runner never approves a baseline
automatically or reports a pending case as catalog PASS.

There is no recorded Demo stream in the currently understood Nuts & Milk engine.
Unknown actor roles and fixed music timing remain explicit limits. Source
annotation and a future public game-source pin are separate work.
