# Experimental Python for older Windows

This opt-in source recipe builds CPython 3.14.6 x86, OpenSSL 3.5.7 and YY-Thunks
1.2.3 with MSVC 14.37.32822 and Windows SDK 10.0.22621.0. It does not replace
the default release interpreter. Tkinter, idlelib, ensurepip/pip and the
optional `_wmi` module are excluded from the runtime.

Set `PYTHON_YY_ROOT` to a **fresh** output directory (default: `build/python-yy`
in this checkout). Build from a Windows host using the recorded MSVC and SDK
installations. The scripts fetch pinned public inputs and verify their hashes.
`source-dependencies.json` and `ssl-inputs.json` beside these scripts are the
authority for dependency URLs and hashes. Files written under `PYTHON_YY_ROOT`
are receipts only and never override those pins. A missing pin or checksum
mismatch stops before extraction; these checks remain active with `python -O`.
No interpreter binaries, local logs, acceptance reports, private ROMs or VM
credentials are stored here.

Run the following scripts from this directory, using the build host Python:

```powershell
python fetch_python_yy.py
python fetch_python_yy_deps.py
python fetch_libffi_yy.py
python patch_python_yy_legacy.py
python patch_python_yy_mkdir.py
python build_python_yy_core.py _freeze_module
python build_python_yy_core.py python
python build_libffi_yy.py
python build_python_yy_core.py _ctypes
python build_python_yy_stdlib.py
python build_python_yy_core.py python
python stage_python_yy_p2.py
python fetch_openssl_yy.py
python build_openssl_yy.py
python build_python_yy_ssl.py
python fetch_python_yy_cacert.py
python stage_python_yy_p3.py
```

Staging performs ordinary base/SSL smoke checks on the host. It does not run
security, race, ACL or full CPython suites. Those checks are reserved for
GitHub; this recipe does not provide a complete CPython security-suite workflow.
The recorded local acceptance used XP SP3 x86 and Win7 SP1 x64; results and ROMs
remain local. Fresh core builds were reproduced separately from the SSL
extension; this is an experimental compatibility port, not a production security
validation.

`python-yy.patch` is a reviewable combined source patch. The build scripts
generate the actual props from `PYTHON_YY_ROOT`; when applying the reference
patch manually, set the MSBuild `YYThunksRoot` property to the extracted YY
directory. Three adaptations cover optional PSS lookup, current-directory
executable lookup, and protected directory creation on XP. The explicit owner
ACE on XP differs from Vista Owner Rights after ownership transfer. Do not treat
positive application checks as validation of those semantics.

OpenSSL keeps certificate and hostname verification enabled. The DLLs use YY's
documented DLL startup wrapper, `/MT`, subsystem 5.01, and the
`no-asm/no-uplink/no-tests/no-apps/no-docs` build options. No cryptographic
implementation is patched. The supplied certifi CA bundle is process-local: set
`SSL_CERT_FILE` to `dist-03/cacert.pem`; Windows' certificate store is
unchanged. Add the bundled Kit directory explicitly to `python314._pth` when
assembling a private application package.

The release packager remains an independent path; its normal installer and MAME
compatibility are not established by this opt-in runtime recipe.
