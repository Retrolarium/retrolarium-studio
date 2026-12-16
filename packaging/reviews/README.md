# SDK qualification evidence

`../release-qualification.json` records the four intended release targets. A
pending entry is a publication refusal, not an instruction to drop that target.

Each target pairs `sdk_image` with `longreach_commit`. The pinned Linux and
macOS images lack a recipe revision label. Their builders look up the commit by
verified image ID. Windows records the checkout used for compilation. Public
builds and the release verifier require a matching revision for each target.
When revisions differ, `SOURCES.md` lists them by target.

Keep the macOS `build_host` field null until the owner approves a build machine.
Then record `model` (hw.model), `architecture`, `macos`, the complete
`xcodebuild -version` output in `xcode`, the `host_sdk` version returned by
xcrun and a boolean `virtualized` from kern.hv_vmm_present. Use the actual guest
configuration for an approved VM. Record the basis for host approval in the
review document. The build compares these fields to the running Mac and the
verifier checks them again in BUILD-INFO.json. The cross compiler's
`compiler_sdk` is tracked separately.

For each exact SDK image, record the source/build identity, linked runtime
libraries, required notices, complete corresponding sources and any required
relinking materials. Record the distributor's basis for using Microsoft
redistributable and static CRT inputs separately from their file hashes. Do not
commit license keys, private purchase records, ROMs or test reports.

The current files are pending checklists for [Windows x86](win-i386.md),
[Windows x64](win-amd64.md), [Linux x64](linux-amd64.md) and
[macOS x64](macos-amd64.md). Every edit requires updating the document hash in
the target's `evidence` list.

The LLVM packaging commands request private linker maps for Studio and the
Windows setup worker under `native/` and for MAME as `mame.map` beside that
directory. Inspect a fresh link. A cache hit that leaves no map does not supply
evidence. Compare archive members with installed dynamic imports and identify
optional plugins separately. Keep raw maps outside Git.

The qualified notes command also generates `SOURCES.md`. Check each link, add
any missing corresponding archives and distribute the index with the six
packages and checksums. Change `status` to `reviewed` only after that review has
actually been completed. An image hash, an EULA file and successful runtime
tests do not alone complete this review.

Package generation must still explicitly mark the resulting package as qualified
and use clean coordinated source pins. Release verification checks both the
package marker and this independent repository record; changing a package's
marker cannot approve an SDK. There is no command-line bypass.
