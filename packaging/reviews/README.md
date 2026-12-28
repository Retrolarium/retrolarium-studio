# SDK qualification evidence

`../release-qualification.json` records the four intended release targets. A
pending entry is a publication refusal, not an instruction to drop that target.

Both build commands compare the Docker image ID with its pin. When
`org.opencontainers.image.revision` is present they also require that revision
to match the selected Longreach recipe. All four current images carry this
label. See [the common checks](qualification.md) and
[the Qt relink instructions](relink.md).

Each target pairs `sdk_image` with `longreach_commit`. Use that exact checkout
for Windows builds. Linux and macOS resolve the recipe from the pinned SDK
record. Public builds and the release verifier require matching revisions. When
revisions differ, `SOURCES.md` lists them by target.

Keep the macOS `build_host` field null until the owner approves a build machine.
Record the approved model (hw.model), architecture, boolean `virtualized` from
kern.hv_vmm_present and recipe. Pin the exact `macos` version by default. To
approve an inclusive version range instead, replace `macos` with both
`macos_min` and `macos_max`. Use major.minor or major.minor.patch for each
endpoint.

For the current `docker` recipe, record `docker_server` as the OS and
architecture from Docker info. The SDK image ID is pinned separately. A `native`
recipe requires the full `xcodebuild -version` output in `xcode` and the SDK
version reported by xcrun in `host_sdk`. The current builder always declares
Docker. Use the actual guest configuration for an approved VM and document the
basis for host approval. Check the same fields against BUILD-INFO.json during
release verification.

For each exact SDK image, record the source/build identity, linked runtime
libraries, required notices, complete corresponding sources and any required
relinking materials. Record the distributor's basis for using Microsoft
redistributable and static CRT inputs separately from their file hashes. Do not
commit license keys, private purchase records, ROMs or test reports.

Read the pending reviews for [Windows x86](win-i386.md),
[Windows x64](win-amd64.md), [Linux x64](linux-amd64.md) and
[macOS x64](macos-amd64.md). Every edit requires updating the document hash in
each affected target's `evidence` list, including shared pages and the relevant
[VC100 x86](microsoft/vc100-x86.md), [VC100 x64](microsoft/vc100-x64.md),
[static CRT](microsoft/xwin-crt.md) and [SDK](microsoft/windows-sdk.md)
dossiers.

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
