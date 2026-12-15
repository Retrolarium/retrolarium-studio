"""Assembler inputs reconstructed from pinned public sources, never ignored payloads."""

import importlib.util
import json
from pathlib import Path
import shutil


def asl_source(kit, cache, upstream, *, windows=False):
    manifest_path = kit / "src/retrolarium_kit/core/toolchains/manifest.json"
    component = json.loads(manifest_path.read_text())["components"]["asl"]
    record = dict(component["corresponding_sources"]["windows-x86_64"])
    from hashlib import sha256

    if sha256(upstream.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError("Pinned upstream ASL source differs from Kit")
    if not windows:
        return upstream, record
    # The Kit transformation has no installed-payload dependency. Give it an
    # isolated source-only tree so preparing a package cannot mutate checkout.
    root = cache / "asl-source-input"
    tools = root / "src/retrolarium_kit/core/toolchains"
    tools.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(manifest_path, tools / "manifest.json")
    dest = tools / record["package_path"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(upstream, dest)
    patch = root / "tools/toolchains/asl-x86-crt.patch"
    patch.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(kit / "tools/toolchains/asl-x86-crt.patch", patch)
    # Kit archives the applied patch and every resulting source. Include the
    # Windows path adapter and its build rules in that same deterministic step.
    compat = Path(__file__).resolve().parents[1] / "windows/compat"
    with patch.open("a", encoding="utf-8", newline="\n") as stream:
        for name in ("tool_paths.c", "tool_paths.h", "tool_paths.cmake"):
            lines = (compat / name).read_text(encoding="utf-8").splitlines()
            stream.write(f"--- /dev/null\n+++ b/{name}\n@@ -0,0 +1,{len(lines)} @@\n")
            stream.writelines(f"+{line}\n" for line in lines)
    spec = importlib.util.spec_from_file_location("kit_asl_source", kit / "tools/toolchains/prepare_asl_x86_sources.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT, module.TOOLCHAINS = root, tools
    output = cache / "asl-llvm-compat.tar.gz"
    digest = module.prepare(output)
    record.update(
        package_path="sources/asl-llvm-compat.tar.gz",
        sha256=digest,
        size=output.stat().st_size,
        source_url="package:sources/asl-llvm-compat.tar.gz",
        revision=component["corresponding_sources"]["windows-x86"]["revision"] + "-unicode",
        upstream_source_url=record["source_url"],
    )
    return output, record
