# Windows Longreach CRT qualification

Both Windows targets are pending. The
[release record](../release-qualification.json) and
[target pins](../../tools/build/targets.json) identify the exact x86 and x64 SDK
images, Longreach CRT receipts and license hashes. The earlier VC100 reviews
cover the legacy build only.

Use Longreach Qt at `b96ce4dab2aacb7cf3cc25c356eeb4d98e8c61fb` and
[its Longreach CRT source record](https://github.com/OpenKaryon/longreach-qt/blob/b96ce4dab2aacb7cf3cc25c356eeb4d98e8c61fb/scripts/build/qt5-windows-xp/h5/crt-source.json)
at `2803907abc408c528101d977e96205c22e040298`. The compact C++23 implementation
uses the system `msvcrt.dll`. The application and installer do not deliver it.
Check the SDK labels and `/opt/h5/source.json`, `libraries.json` and `LICENSE`
against those pins. Reproduce the SDK from the matching public recipes. Record
the compiler, target, flags and archive inputs separately for each CPU.

Follow the [offline package recipe](../../tools/windows/README.md) with the
coordinated source commits. Repeat [static relinking](relink.md) using the
Longreach CRT path in `tools/windows/native.py`. Check the actual map files, the
Kit assembler sources, Python, OpenSSL, YY-Thunks, MAME and setup against the
notice inventory. Keep the exact source links and archive hashes available. The
bootstrap must carry just the setup worker. Compare its entire payload to the
ZIP. Check installation, startup, Unicode paths, large files and playtest on XP
SP3 x86 and Windows 7 SP1 x64 as well as a current Windows host.

Before changing either status, record the results and any remaining limits here,
update the evidence hashes and obtain the redistribution and relinking review
for that image. Rebuild with the public flag and verify the resulting
four-platform matrix independently.
