# SDK qualification evidence

`../release-qualification.json` records the four intended release targets. A
pending entry is a publication refusal, not an instruction to drop that target.

For each exact SDK image, record the source/build identity, linked runtime
libraries, required notices, complete corresponding sources and any required
relinking materials. Record the distributor's basis for using Microsoft
redistributable and static CRT inputs separately from their file hashes. Do not
commit license keys, private purchase records, ROMs or test reports.

Once the evidence is complete, add its portable document here, pin its SHA-256
in the target's `evidence` list and record the exact `sdk_image`. Change
`status` to `reviewed` only after that review has actually been completed. An
image hash, an EULA file and successful runtime tests do not alone complete this
review.

Package generation must still explicitly mark the resulting package as qualified
and use clean coordinated source pins. Release verification checks both the
package marker and this independent repository record; changing a package's
marker cannot approve an SDK. There is no command-line bypass.
